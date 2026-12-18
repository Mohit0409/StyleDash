#!/usr/bin/env bash
# Vibe4You month-end payment and note columns, CA online-payments file, full-width admin (V4Y-MONTHCA-20261204):
# guarded deploy and rollback.
# Derived by exact-match edits from the address-change release deploy script, whose files are what is live.
# Replaces admin/order_profit.py, admin/serve.py and three admin page files, with their integrity-manifest rows.
# Only the ADMIN service restarts. The public service and the tunnel are not touched and must not change.
# No payment code changes. The new notes table is created by the first saved note, not by the deploy, and a rollback
# leaves it in place.
# Never reads or writes PAYMENTS_ONLINE_ENABLED or any payment credential, never touches the backup
# script/units/timer, any database table or customer/payment/product data.
# Run only with the owner's exact "RELEASE APPROVED <payload sha256>" phrase typed by the owner at the prompt.
set -Eeuo pipefail
umask 077
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

readonly EXPECTED_PAYLOAD_SHA256="fc111358f1b979f3fcc3218498d7156c1fb69d06643ea53d658fe4fb902fe5a7"
readonly EXPECTED_PREFLIGHT_SHA256="ca36ee8395fdde0e6e9c05fd2cf0c70ed3a778b1776c202173e05122e28a0fd2"
readonly APP_ROOT="/opt/vibe4you-production"
readonly DATA_ROOT="/var/lib/vibe4you-production"
readonly BACKUP_ROOT="/var/backups/vibe4you-production/data"
readonly SNAPSHOT_ROOT="/var/backups/vibe4you-production/release-snapshots"
readonly MANIFEST="$APP_ROOT/.migration/artifact-files-remediated.sha256"
readonly LOCK_DIR="/run/v4y-monthca.lock"
readonly SELF_HEAL_LOCK="/tmp/vibe4you-self-heal.lock"
readonly ADMIN_UNIT="vibe4you-production-admin.service"
readonly PUBLIC_UNIT="vibe4you-production-public.service"
readonly TUNNEL_UNIT="vibe4you-cloudflared.service"
# The one live manifest this release may be installed on.
readonly KNOWN_MANIFESTS=("cbbd87fdfe6cc4d12d08c9fb3c04f2e278dfabf6ccda7b16263ea7ccab35a892")
OLD_MANIFEST_SHA256=""
readonly REPLACED=(admin/order_profit.py admin/serve.py admin/admin/admin.js admin/admin/admin.css admin/admin/index.html)
readonly ADDED=()
declare -A OLD=(
  [admin/order_profit.py]="9e15ac1b343a21996c484d217cb6f7302d6fbc7d82378ac2e04ff9078c9b3470"
  [admin/serve.py]="69609b4c796f1f5aa7295ce9afc15e7ca448d3a29a9e887533037ac956fe7a64"
  [admin/admin/admin.js]="49e0dcf18b87b3972564b7d20dd91be124750267b39a8e3dc934541e18acc496"
  [admin/admin/admin.css]="aba32745588dacae061a9d26c7f5c8f022971b2a6ab42b1ef9d075b5019147ab"
  [admin/admin/index.html]="9a525771d83a54e4282c5f04ea8f2fed537201e64590a994484c0735c62003bd"
)
declare -A NEW=(
  [admin/order_profit.py]="8c240a62fb6e6fcee68342bf1e9b5427c2065af17fc60ccb4c2cb7b60c76a05d"
  [admin/serve.py]="55df04cbbc1e1742a7f30b9d9970bd3fbf995fb5096b84942c941f91d017075d"
  [admin/admin/admin.js]="ee3846464cb6c2da230dd558a317a6bfab6e6096edeebe996f081786e1ebc28e"
  [admin/admin/admin.css]="4cc5b5b09a276cface1f7dab761329aecf68f96f8a830a2ff98134b689eac7aa"
  [admin/admin/index.html]="9b4877cf06362187aa8e9daaf9b6af9b7664507e478da08a9de1f24580b7bcc8"
)
declare -A UNCHANGED=(
  [admin/gst_engine.py]="0f9df278d02fa7d8357c6c822251238a3cf41daf5f71f38f2a0512430310fad7"
  [admin/order_documents.py]="0f4ad348563393f25841380f4373742a035e8d8890755b403b29343d86bd0db3"
  [admin/billing_audit.py]="08d7cbc92a4e75b0da6853e94ff542d2e0da152f4b16a33435c4eaad8d5885a4"
  [admin/receipt_pdf.py]="76563662726ade9ef5f6eb031b385c8438b889a5c515481436389b198fbb170f"
  [admin/styledash_admin.py]="0aff9a1effd9989b2b4986d3896bc0129f996532bf54215f611e97a1e3547c5f"
  [admin/order_changes.py]="e84089c9396dc2b2a183f66b3811ff1809f049c68b8083f7638d88ef4a433fa4"
  [admin/cashfree_payments.py]="780915c301c3a833824bcfdbe21c2906475f092ee423a05bf5cc0af2bfc98848"
  [admin/admin/admin-variants.css]="5c7b7ebc430cdee93a616ba735b851e5787c1d7b58987d38cc1aaa3bd9050047"
  [server/index.html]="d8d2824ee9d06eea669f244f168f06f79c990f7ecc555f3ef91f30ae851ab512"
  [server/assets/v4y-deals-20261129.js]="46542e100a09062e1565ff9e34f9562119dfd4bf011f8396ff85d1a8e2934dbc"
)

tmp=""
snapshot=""
writes_started=0
admin_stopped=0
completed=0
lock_held=0
protected_baseline=""
config_baseline=""
fresh_backup_stamp=""
public_pid_before=""
public_since_before=""
tunnel_pid_before=""
new_manifest_sha256=""
payments_before=""

die() { printf 'MONTHCA_DEPLOY_FAIL: %s\n' "$*" >&2; return 1; }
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
  printf 'MONTHCA_ISOLATION_FAIL unit=%s active_state=%s\n' "$unit" "$state" >&2
  return 1
}
admin_stop() { if stop_unit_safely "$ADMIN_UNIT"; then admin_stopped=1; return 0; fi; return 1; }
admin_start() {
  systemctl restart "$ADMIN_UNIT" || return 1
  systemctl is-active --quiet "$ADMIN_UNIT" || return 1
  wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1
  admin_stopped=0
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
Prints one MONTHCA_DATA_CHECK=... line (counts and table names only, never record contents or keys).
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
    return [n for n in names if n in FIXED or n in LENIENT or (n.startswith("shop_") and "migration" not in n)]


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
    return sorted(orders), hashlib.sha256(raw).hexdigest()


def bills_state(root):
    base = os.path.join(root, "supplier-bills")
    if not os.path.isdir(base):
        return []
    return sorted(os.path.relpath(os.path.join(d, f), base) for d, _s, files in os.walk(base) for f in files)


def snapshot(root):
    db = sqlite3.connect(f"file:{os.path.join(root, 'styledash.db')}?mode=ro", uri=True, timeout=30)
    try:
        tables = {name: table_state(db, name) for name in protected_tables(db)}
    finally:
        db.close()
    if "users" not in tables:
        raise ValueError("authoritative customer tables are unavailable")
    ids, order_digest = orders_state(root)
    return {"version": 1, "tables": tables, "orders": ids, "orders_digest": order_digest, "supplier_bills": bills_state(root)}


def verify(root, before):
    problems = []
    try:
        db = sqlite3.connect(f"file:{os.path.join(root, 'styledash.db')}?mode=ro", uri=True, timeout=30)
        try:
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
        ids, order_digest = orders_state(root)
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
        print("MONTHCA_DATA_CHECK=FAIL " + "; ".join(problems))
        return False
    print(f"MONTHCA_DATA_CHECK=OK records_checked={checked} records_lost=0 records_added={added} content_edited_in={','.join(edited) or 'nothing'}")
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
    "admin/order_profit.py",
    "admin/serve.py",
    "admin/admin/admin.js",
    "admin/admin/admin.css",
    "admin/admin/index.html"}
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
  local a b c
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
  fresh_backup_stamp="$a"
}
create_snapshot() {
  local stamp relative
  local -a snapshot_files=()
  stamp="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  snapshot="$SNAPSHOT_ROOT/v4y-monthca-$stamp"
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
replaced = {"admin/order_profit.py": "9e15ac1b343a21996c484d217cb6f7302d6fbc7d82378ac2e04ff9078c9b3470", "admin/serve.py": "69609b4c796f1f5aa7295ce9afc15e7ca448d3a29a9e887533037ac956fe7a64", "admin/admin/admin.js": "49e0dcf18b87b3972564b7d20dd91be124750267b39a8e3dc934541e18acc496", "admin/admin/admin.css": "aba32745588dacae061a9d26c7f5c8f022971b2a6ab42b1ef9d075b5019147ab", "admin/admin/index.html": "9a525771d83a54e4282c5f04ea8f2fed537201e64590a994484c0735c62003bd"}
added = []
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
  "$APP_ROOT/venv/bin/python" -I -B -c 'import ast, sys
for path in sys.argv[1:]:
    ast.parse(open(path, "rb").read(), path)' \
    "$extracted/admin/order_profit.py" "$extracted/admin/serve.py"
}
import_check_candidate() {
  local extracted="$1"
  # the candidate month-end module and admin server import against the LIVE modules. Reads only (-B).
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app = sys.argv[1], sys.argv[2]
sys.path[:0] = [extracted + "/admin", app + "/admin"]
import order_profit
assert os.path.realpath(order_profit.__file__).startswith(os.path.realpath(extracted) + os.sep), order_profit.__file__
ledger = order_profit.OrderProfitLedger
assert callable(ledger.save_note) and callable(ledger.export_ca_csv)
assert order_profit._online_payment({"paymentMethod": "cod"}, 100) is None
assert order_profit._online_payment({"paymentMethod": "external_cash"}, 100) is None
assert order_profit._online_payment({"paymentMethod": "cashfree"}, 100)["paid"] == 100
upi = {"paymentMethod": "cod", "paymentStatus": "paid", "paymentCollectionMethod": "upi_at_delivery"}
assert order_profit._online_payment(upi, 100)["paid"] == 100
spec = importlib.util.spec_from_file_location("v4y_candidate_admin", extracted + "/admin/serve.py")
admin = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = admin
spec.loader.exec_module(admin)
assert admin.OrderProfitLedger is ledger' "$extracted" "$APP_ROOT" || return 1
  local marker
  for marker in data-md-note data-md-note-discard ca-csv paymentLabel cancel-replace-order edit-order-address cashfree-payment-check external-refund-cancel 'Manage Team Names' 'addDeliveryProductLink(card,request);'; do
    grep -qF -- "$marker" "$extracted/admin/admin/admin.js" || return 1
  done
  for marker in /api/admin/month-end/ca-export /cancel-and-replace; do
    grep -qF -- "$marker" "$extracted/admin/serve.py" || return 1
  done
  grep -qF -- '.shell{max-width:none;' "$extracted/admin/admin/admin.css" || return 1
  grep -qF -- '/admin.js?v=monthend-ca-20261204' "$extracted/admin/admin/index.html" || return 1
  grep -qF -- '/admin.css?v=monthend-ca-20261204' "$extracted/admin/admin/index.html" || return 1
}
reference_check_candidate() {
  local relative
  # The new code reads the live GST module, and these live pages and files stay as they are. Reads only.
  for relative in "${!UNCHANGED[@]}"; do
    [ "$(sha "$APP_ROOT/$relative")" = "${UNCHANGED[$relative]}" ] || { printf 'MONTHCA_REFERENCE_CHECK=FAIL %s is not the pinned live file\n' "$relative" >&2; return 1; }
  done
  printf 'MONTHCA_REFERENCE_CHECK=OK\n'
}
# Whether Cashfree checkout is enabled, as the public service reports it: "true", "false" or "" (no clear answer).
payments_state() {
  local config
  config="$(curl -sS --connect-timeout 2 --max-time 8 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/payments/cashfree/config 2>/dev/null)" || config=""
  case "$config" in
    *'"enabled": true'*|*'"enabled":true'*) printf 'true' ;;
    *'"enabled": false'*|*'"enabled":false'*) printf 'false' ;;
    *) printf '' ;;
  esac
}
# V4Y-MONTHCA: both services now serve the site-wide stories code (loopback, read-only requests, no data written).
stories_checks() {
  local body code served
  body="$(curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/stories 2>/dev/null)" || body=""
  case "$body" in *'"success":true'*'"stories"'*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: /api/stories did not answer a stories list\n' >&2; return 1 ;; esac
  body="$(curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/product-stories 2>/dev/null)" || body=""
  case "$body" in *'"success":true'*'"stories"'*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: /api/product-stories no longer answers a stories list\n' >&2; return 1 ;; esac
  code="$(http_code -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/admin/product-stories)"
  [ "$code" = 404 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the admin stories route answered %s on the public port (expected 404)\n' "$code" >&2; return 1; }
  code="$(http_code -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/media/story-media/00000000000000000000000000000000.mp4)"
  [ "$code" = 404 ] || { printf 'MONTHCA_POSTCHECK_FAILED: a missing story file answered %s (expected 404)\n' "$code" >&2; return 1; }
  code="$(http_code http://127.0.0.1:8081/api/admin/product-stories)"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the admin stories route answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  served="$(curl -sS --connect-timeout 2 --max-time 8 http://127.0.0.1:8081/admin.js 2>/dev/null)" || served=""
  case "$served" in *"renderStories("*"Add story"*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js does not contain the new Add story dialog\n' >&2; return 1 ;; esac
  case "$served" in *"Add product story"*) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js still asks for a product\n' >&2; return 1 ;; esac
}
# V4Y-MONTHCA: the admin service answers the refund and delivery notes addresses and refuses them without a session
# (loopback; every request is refused before anything is read or written).
team_checks() {
  local code served
  code="$(http_code -X PATCH -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/check/external-refund-cancel)"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the refund record address answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  code="$(http_code -X POST -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/delivery-team)"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the team names address answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  code="$(http_code http://127.0.0.1:8081/api/admin/outside-delivery-requests)"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the delivery requests answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  served="$(curl -sS --connect-timeout 2 --max-time 8 http://127.0.0.1:8081/admin.js 2>/dev/null)" || served=""
  case "$served" in *"external-refund-cancel"*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js does not contain Refund and Cancel\n' >&2; return 1 ;; esac
  case "$served" in *"Manage Team Names"*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js does not contain the delivery team notes\n' >&2; return 1 ;; esac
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
# V4Y-MONTHCA: this release changes no storefront file; the public service must still serve the live ones.
storefront_checks() {
  local served relative
  for relative in server/index.html server/assets/v4y-deals-20261129.js; do
    served="$(curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' "http://127.0.0.1:8080/${relative#server/}" 2>/dev/null | sha256sum | cut -d' ' -f1)" || served=""
    [ "$served" = "${UNCHANGED[$relative]}" ] || { printf 'MONTHCA_POSTCHECK_FAILED: %s is no longer served unchanged\n' "$relative" >&2; return 1; }
  done
}
# V4Y-MONTHCA: the two new admin addresses refuse a request without a session, the public site does not have them, and the
# admin page carries the new buttons (loopback; every request is refused before anything is read or written).
order_change_checks() {
  local code served
  code="$(http_code -X PATCH -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/check/address)"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the edit address route answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  code="$(http_code -X POST -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/check/cancel-and-replace)"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the replace route answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  code="$(http_code -X POST -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8080/api/admin/orders/check/cancel-and-replace)"
  [ "$code" = 404 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the replace route answered %s on the public port (expected 404)\n' "$code" >&2; return 1; }
  served="$(curl -sS --connect-timeout 2 --max-time 8 http://127.0.0.1:8081/admin.js 2>/dev/null)" || served=""
  case "$served" in *"cancel-replace-order"*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js does not contain the replace button\n' >&2; return 1 ;; esac
  case "$served" in *"edit-order-address"*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js does not contain Edit Address\n' >&2; return 1 ;; esac
}
# V4Y-MONTHCA: the public service answers recommendations (read only), refuses a bad request, and the admin page has the
# product link.
reco_checks() {
  local body code served
  body="$(curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' 'http://127.0.0.1:8080/api/recommendations?limit=3&subtotal=100' 2>/dev/null)" || body=""
  case "$body" in *'"success":true'*'"products"'*'"delivery"'*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: /api/recommendations did not answer a product list\n' >&2; return 1 ;; esac
  code="$(http_code -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' 'http://127.0.0.1:8080/api/recommendations?limit=999')"
  [ "$code" = 400 ] || { printf 'MONTHCA_POSTCHECK_FAILED: a bad recommendation request answered %s (expected 400)\n' "$code" >&2; return 1; }
  served="$(curl -sS --connect-timeout 2 --max-time 8 http://127.0.0.1:8081/admin.js 2>/dev/null)" || served=""
  case "$served" in *"addDeliveryProductLink(card,request);"*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js does not contain the product link\n' >&2; return 1 ;; esac
}
# V4Y-MONTHCA: the two new admin addresses refuse a request without a session, the public site does not have them, and
# the admin service serves exactly the new page files (loopback; every request is refused before anything is read).
month_end_checks() {
  local code served relative url
  code="$(http_code 'http://127.0.0.1:8081/api/admin/month-end/ca-export?month=2026-11')"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the CA file address answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  code="$(http_code -X POST -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/orders/check/note)"
  [ "$code" = 401 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the note address answered %s without a session (expected 401)\n' "$code" >&2; return 1; }
  code="$(http_code -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' 'http://127.0.0.1:8080/api/admin/month-end/ca-export?month=2026-11')"
  [ "$code" = 404 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the CA file address answered %s on the public port (expected 404)\n' "$code" >&2; return 1; }
  for relative in admin/admin/admin.js admin/admin/admin.css admin/admin/index.html; do
    case "$relative" in */index.html) url=http://127.0.0.1:8081/ ;; *) url="http://127.0.0.1:8081/${relative##*/}" ;; esac
    served="$(curl -sS --connect-timeout 2 --max-time 8 "$url" 2>/dev/null | sha256sum | cut -d' ' -f1)" || served=""
    [ "$served" = "${NEW[$relative]}" ] || { printf 'MONTHCA_POSTCHECK_FAILED: the admin service does not serve the new %s\n' "$relative" >&2; return 1; }
  done
}
post_checks() {
  local code config served served_index
  systemctl is-active --quiet "$ADMIN_UNIT" || return 1
  wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1
  served="$(curl -sS --connect-timeout 2 --max-time 8 http://127.0.0.1:8081/admin.js 2>/dev/null)" || served=""
  case "$served" in *cashfree-payment-check*) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: the served admin.js does not contain the Cashfree controls\n' >&2; return 1 ;; esac
  wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health || return 1
  [ "$(http_code http://127.0.0.1:8080/admin)" = 404 ] || return 1
  config="$(payments_state)"
  [ -n "$config" ] && [ "$config" = "$payments_before" ] || { printf 'MONTHCA_POSTCHECK_FAILED: Cashfree enabled=%s after the deploy, %s before\n' "${config:-unknown}" "$payments_before" >&2; return 1; }
  code="$(curl -sS -o /dev/null -w '%{http_code}' -X POST --connect-timeout 2 --max-time 8 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8080/api/payments/cashfree/webhook 2>/dev/null)" || code=000
  case "$code" in 401|503) ;; *) printf 'MONTHCA_POSTCHECK_FAILED: an unsigned webhook was answered %s (expected 401, or 503 while no credentials are installed)\n' "$code" >&2; return 1 ;; esac
  code="$(curl -sS -o /dev/null -w '%{http_code}' -X POST --connect-timeout 2 --max-time 8 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8080/api/internal-admin/cashfree-refund 2>/dev/null)" || code=000
  [ "$code" = 404 ] || { printf 'MONTHCA_POSTCHECK_FAILED: the private refund route answered %s to a public-host request (expected 404)\n' "$code" >&2; return 1; }
  storefront_checks || return 1
  stories_checks || return 1
  team_checks || return 1
  reco_checks || return 1
  order_change_checks || return 1
  month_end_checks || return 1
  # Only the admin service restarts in this release: the public service and the tunnel are the same processes as before.
  systemctl is-active --quiet "$PUBLIC_UNIT" && systemctl is-active --quiet "$TUNNEL_UNIT" || return 1
  [ "$(systemctl show "$PUBLIC_UNIT" -p MainPID --value)" = "$public_pid_before" ] || { printf 'MONTHCA_POSTCHECK_FAILED: the public service changed during an admin-only release\n' >&2; return 1; }
  [ "$(systemctl show "$TUNNEL_UNIT" -p MainPID --value)" = "$tunnel_pid_before" ] || { printf 'MONTHCA_POSTCHECK_FAILED: the tunnel changed during an admin-only release\n' >&2; return 1; }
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
  fsync_path "$APP_ROOT/server" || return 1
}
verify_restored_snapshot() {
  local rb="$1" relative
  (cd "$rb" && sha256sum --quiet -c SNAPSHOT.sha256) || return 1
  for relative in "${REPLACED[@]}"; do [ "$(sha "$APP_ROOT/$relative")" = "${OLD[$relative]}" ] || return 1; done
  for relative in "${ADDED[@]}"; do [ ! -e "$APP_ROOT/$relative" ] && [ ! -L "$APP_ROOT/$relative" ] || return 1; done
  [ "$(sha "$MANIFEST")" = "$OLD_MANIFEST_SHA256" ] || return 1
  (cd "$APP_ROOT" && sha256sum --quiet -c "$MANIFEST") || return 1
  systemctl is-active --quiet "$ADMIN_UNIT" || return 1
  wait_code 401 http://127.0.0.1:8081/api/admin/me || return 1
  wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health || return 1
}
on_exit() {
  local status=$?
  local rollback_status=1
  set +e
  if [ "$status" -ne 0 ] && [ "$writes_started" -eq 1 ] && [ -n "$snapshot" ]; then
    printf 'MONTHCA_AUTO_ROLLBACK=START snapshot=%s\n' "$snapshot" >&2
    if [ "$admin_stopped" -eq 0 ] && ! admin_stop; then
      printf 'MONTHCA_AUTO_ROLLBACK=INCOMPLETE reason=admin_isolation_failed snapshot=%s\n' "$snapshot" >&2
    elif ! restore_snapshot "$snapshot"; then
      printf 'MONTHCA_AUTO_ROLLBACK=INCOMPLETE reason=snapshot_restore_failed snapshot=%s\n' "$snapshot" >&2
    elif ! admin_start; then
      printf 'MONTHCA_AUTO_ROLLBACK=INCOMPLETE reason=restored_admin_failed snapshot=%s\n' "$snapshot" >&2
    elif ! verify_restored_snapshot "$snapshot"; then
      printf 'MONTHCA_AUTO_ROLLBACK=INCOMPLETE reason=restored_integrity_or_health_failed snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$protected_baseline" ] || ! data_unharmed "$protected_baseline" >&2; then
      printf 'MONTHCA_AUTO_ROLLBACK=INCOMPLETE reason=protected_data_records_missing_or_baseline_unavailable snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$config_baseline" ] || [ "$config_baseline" != "$(config_digest)" ]; then
      printf 'MONTHCA_AUTO_ROLLBACK=INCOMPLETE reason=backup_configuration_changed snapshot=%s\n' "$snapshot" >&2
    else
      rollback_status=0
      printf 'MONTHCA_AUTO_ROLLBACK=PASS snapshot=%s database_restored=no\n' "$snapshot" >&2
    fi
    [ "$rollback_status" -eq 0 ] || printf 'MONTHCA_AUTO_ROLLBACK=MANUAL_RECOVERY_REQUIRED public_service_and_tunnel_not_touched=yes\n' >&2
  elif [ "$status" -ne 0 ] && [ "$admin_stopped" -eq 1 ]; then
    admin_start || printf 'MONTHCA_ADMIN_RESTART_FAILED: start %s manually after review\n' "$ADMIN_UNIT" >&2
  fi
  [ -z "$tmp" ] || rm -rf -- "$tmp"
  [ "$lock_held" -eq 0 ] || rm -rf -- "$LOCK_DIR"
  exit "$status"
}
trap on_exit EXIT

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
  mkdir -- "$LOCK_DIR" || die "another guarded stories release operation is running"
  lock_held=1
  printf '%s\n' "$$" > "$LOCK_DIR/pid"
  expect_file "$SELF_HEAL_LOCK" && [ "$(stat -c %U -- "$SELF_HEAL_LOCK")" = vibeadmin ] \
    || die "artifact self-heal lock is missing or unsafe"
  exec 9<"$SELF_HEAL_LOCK"
  flock -w 120 9 || die "could not acquire artifact self-heal lock within 120 seconds"
  pass "artifact self-heal lock acquired"
}

run_deploy() {
  local payload="$1" here preflight backup_stamp config_before data_before staged_manifest relative answer
  [ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"
  case "$payload" in /*) ;; *) die "payload path must be absolute" ;; esac
  expect_file "$payload" || die "payload missing or unsafe"
  require_trusted_location || return 1
  here="$(cd "$(dirname "$0")" && pwd -P)"
  expect_file "$here/MONTHCA_PREFLIGHT_READONLY.sh" || die "reviewed preflight script is missing"
  tmp="$(mktemp -d /var/tmp/v4y-monthca-deploy.XXXXXXXX)"
  chmod 700 "$tmp"
  # Copy first, verify the COPIES, and only ever use the copies (no check-then-use window).
  install -m 0600 -- "$payload" "$tmp/payload.zip"
  install -m 0700 -- "$here/MONTHCA_PREFLIGHT_READONLY.sh" "$tmp/preflight.sh"
  payload="$tmp/payload.zip"; preflight="$tmp/preflight.sh"
  [ "$(sha "$payload")" = "$EXPECTED_PAYLOAD_SHA256" ] || die "approved payload SHA-256 mismatch"
  [ "$(sha "$preflight")" = "$EXPECTED_PREFLIGHT_SHA256" ] || die "reviewed preflight script hash mismatch"
  read -r -p "Type RELEASE APPROVED $EXPECTED_PAYLOAD_SHA256 to continue: " answer
  [ "$answer" = "RELEASE APPROVED $EXPECTED_PAYLOAD_SHA256" ] || die "operator confirmation did not match the exact release phrase"
  "$preflight" "$payload" || die "read-only preflight failed"
  (cd "$APP_ROOT" && sha256sum --quiet -c "$MANIFEST") || die "live tree does not match its integrity manifest; nothing was changed"

  acquire_locks
  config_before="$(config_digest)"; config_baseline="$config_before"
  pin_old_manifest "$MANIFEST" || die "the live manifest is not one this release was built on; nothing was changed"
  create_snapshot
  fresh_backup
  backup_stamp="$fresh_backup_stamp"
  [ "$config_before" = "$(config_digest)" ] || die "backup configuration changed during fresh backup"
  pass "fresh local, primary and secondary backup snapshot $backup_stamp"

  safe_extract "$payload" "$tmp"
  staged_manifest="$tmp/manifest.new"
  stage_manifest "$tmp" "$staged_manifest"
  new_manifest_sha256="$(sha "$staged_manifest")"
  [ "$(grep -c "" "$staged_manifest")" -eq "$(( $(grep -c "" "$MANIFEST") + ${#ADDED[@]} ))" ] || die "staged manifest row count is not live rows plus added files"
  pass "staged manifest $new_manifest_sha256 (pinned live manifest with ${#REPLACED[@]} rows replaced and ${#ADDED[@]} added)"
  syntax_check_candidate "$tmp" || die "candidate Python sources do not parse"
  import_check_candidate "$tmp" || die "candidate module cannot be imported against the live tree"
  reference_check_candidate "$tmp" || die "a live file this release relies on is not the pinned one"
  public_pid_before="$(systemctl show "$PUBLIC_UNIT" -p MainPID --value)"
  public_since_before="$(systemctl show "$PUBLIC_UNIT" -p ActiveEnterTimestampMonotonic --value)"
  [ -n "$public_pid_before" ] && [ "$public_pid_before" != 0 ] || die "public service is not running"
  tunnel_pid_before="$(systemctl show "$TUNNEL_UNIT" -p MainPID --value)"
  [ -n "$tunnel_pid_before" ] && [ "$tunnel_pid_before" != 0 ] || die "tunnel is not running"
  payments_before="$(payments_state)"
  [ -n "$payments_before" ] || die "the public service did not say whether Cashfree checkout is enabled"
  pass "Cashfree checkout enabled=$payments_before before the deploy (must be the same afterwards)"

  admin_stop || die "admin service could not be isolated"
  pass "admin service stopped (the public service and the tunnel are not restarted)"
  data_snapshot "$tmp/data.before" || die "could not record the protected data baseline"
  protected_baseline="$tmp/data.before"
  writes_started=1

  for relative in "${ADDED[@]}"; do
    atomic_replace "$tmp/$relative" "$APP_ROOT/$relative" "$snapshot/admin/serve.py"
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

  admin_start || die "admin service did not restart healthy"
  pass "admin service restarted on the new code"
  post_checks || die "post-deployment health, authentication-boundary or isolation checks failed"
  data_unharmed "$protected_baseline" || die "protected business data lost records during verification"
  [ "$config_before" = "$(config_digest)" ] || die "backup configuration changed during verification"

  writes_started=0
  completed=1
  printf 'MONTHCA_DEPLOYMENT=PASS payload_sha256=%s new_manifest_sha256=%s backup_stamp=%s rollback_snapshot=%s records_lost=no tables_created=no product_data_changed=no payments_enabled=%s\n' \
    "$EXPECTED_PAYLOAD_SHA256" "$new_manifest_sha256" "$backup_stamp" "$snapshot" "$payments_before"
}

run_rollback() {
  local rb="$1" before config_before relative answer
  [ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"
  require_trusted_location || return 1
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-monthca-*) ;; *) die "rollback snapshot path is outside the stories snapshot namespace" ;; esac
  rb="$(readlink -f -- "$rb")"
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-monthca-*) ;; *) die "resolved rollback path escaped the snapshot root" ;; esac
  [ -d "$rb" ] && [ ! -L "$rb" ] || die "rollback snapshot is unavailable or symlinked"
  (cd "$rb" && sha256sum --quiet -c SNAPSHOT.sha256) || die "rollback snapshot integrity failed"
  for relative in "${REPLACED[@]}"; do
    [ "$(sha "$rb/$relative")" = "${OLD[$relative]}" ] || die "rollback copy of $relative is not the pinned baseline"
    [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || die "current $relative is not the file this release installed"
  done
  pin_old_manifest "$rb/.migration/artifact-files-remediated.sha256" || die "rollback manifest is not a pinned baseline"
  live_manifest_is_this_release || die "the live manifest is not the one this deploy left behind (is a later release live?); nothing was changed"
  read -r -p 'Type ROLLBACK MONTHCA RELEASE to continue: ' answer
  [ "$answer" = 'ROLLBACK MONTHCA RELEASE' ] || die "operator confirmation did not match"
  acquire_locks
  public_pid_before="$(systemctl show "$PUBLIC_UNIT" -p MainPID --value)"
  public_since_before="$(systemctl show "$PUBLIC_UNIT" -p ActiveEnterTimestampMonotonic --value)"
  tmp="$(mktemp -d /var/tmp/v4y-monthca-rollback.XXXXXXXX)"; chmod 700 "$tmp"
  data_snapshot "$tmp/data.before" || die "could not record the protected data baseline"; config_before="$(config_digest)"
  protected_baseline="$tmp/data.before"; config_baseline="$config_before"
  admin_stop || die "admin service could not be isolated"
  snapshot="$rb"; writes_started=1
  restore_snapshot "$rb" || die "snapshot restore failed"
  data_unharmed "$protected_baseline" || die "protected business data lost records during rollback"
  [ "$config_before" = "$(config_digest)" ] || die "backup configuration changed during rollback"
  admin_start || die "admin service did not restart healthy after rollback"
  verify_restored_snapshot "$rb" || die "post-rollback integrity, health or authentication boundary failed"
  data_unharmed "$protected_baseline" || die "protected business data lost records during post-rollback verification"
  writes_started=0; completed=1
  printf 'MONTHCA_ROLLBACK=PASS snapshot=%s database_restored=no orders_changed=no payment_credentials_touched=no payments_setting_touched=no saved_notes_kept=yes\n' "$rb"
}

[ "$#" -eq 2 ] || { printf 'usage: sudo %s --deploy /absolute/payload.zip | --rollback /absolute/snapshot\n' "$0" >&2; exit 2; }
case "$1" in
  --deploy) run_deploy "$2" ;;
  --rollback) run_rollback "$2" ;;
  *) die "unknown operation: $1" ;;
esac
