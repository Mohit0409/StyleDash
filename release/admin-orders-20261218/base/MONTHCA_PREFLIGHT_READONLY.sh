#!/usr/bin/env bash
# Vibe4You month-end columns, CA file and full-width admin (V4Y-MONTHCA-20261204): READ-ONLY production preflight.
# Derived by exact-match edits from the address-change release preflight.
# Contains ONLY read commands (sha256sum, stat, test, grep, systemctl show/is-active, ss, df, python3 -I -c reading a zip).
# It never writes, restarts, installs or deletes anything and is NOT a deploy script.
# Works unprivileged (root-only checks are reported SKIPPED); run with sudo for the full set.
set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

APP=/opt/vibe4you-production
MANIFEST="$APP/.migration/artifact-files-remediated.sha256"
DATA=/var/lib/vibe4you-production
EXPECTED_MANIFESTS="cbbd87fdfe6cc4d12d08c9fb3c04f2e278dfabf6ccda7b16263ea7ccab35a892"
EXPECTED_PAYLOAD_SHA256="fc111358f1b979f3fcc3218498d7156c1fb69d06643ea53d658fe4fb902fe5a7"
declare -A OLD=(
  [admin/order_profit.py]="9e15ac1b343a21996c484d217cb6f7302d6fbc7d82378ac2e04ff9078c9b3470"
  [admin/serve.py]="69609b4c796f1f5aa7295ce9afc15e7ca448d3a29a9e887533037ac956fe7a64"
  [admin/admin/admin.js]="49e0dcf18b87b3972564b7d20dd91be124750267b39a8e3dc934541e18acc496"
  [admin/admin/admin.css]="aba32745588dacae061a9d26c7f5c8f022971b2a6ab42b1ef9d075b5019147ab"
  [admin/admin/index.html]="9a525771d83a54e4282c5f04ea8f2fed537201e64590a994484c0735c62003bd"
)
NEW_ROWS=()
declare -A IMPORTED=(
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
PASS=0; FAIL=0; SKIP=0
ok()   { PASS=$((PASS + 1)); printf 'PASS  %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); printf 'FAIL  %s\n' "$1"; }
skip() { SKIP=$((SKIP + 1)); printf 'SKIP  %s\n' "$1"; }
chk()  { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }
sha()  { sha256sum -- "$1" 2>/dev/null | awk '{print $1}'; }

echo "== identity"; echo "host=$(hostname) user=$(id -un) uid=$(id -u) time=$(date -u +%FT%TZ)"

echo "== integrity manifest"
found="$(sha "$MANIFEST")"
case " $EXPECTED_MANIFESTS " in *" ${found:-none} "*) ok "live manifest is a pinned baseline $found" ;; *) bad "live manifest differs from the pinned baseline (got ${found:-unreadable})" ;; esac

echo "== files this release replaces must equal the pinned live baseline AND their manifest rows"
for rel in "${!OLD[@]}"; do
  live="$(sha "$APP/$rel")"
  row="$(awk -v p="$rel" '$2 == p {print $1}' "$MANIFEST")"
  [ "$live" = "${OLD[$rel]}" ] && ok "$rel live bytes equal pinned baseline" || bad "$rel live bytes ${live:-unreadable} differ from pinned ${OLD[$rel]}"
  [ "$row" = "${OLD[$rel]}" ] && ok "$rel manifest row equals pinned baseline" || bad "$rel manifest row ${row:-missing} differs"
done

echo "== files this release adds must not exist yet"
for rel in "${NEW_ROWS[@]}"; do
  [ ! -e "$APP/$rel" ] && ok "$rel absent on disk" || bad "$rel already exists"
  grep -q " $rel\$" "$MANIFEST" && bad "$rel already in manifest" || ok "$rel absent from manifest"
done

echo "== live modules this release imports must equal their pinned bytes and manifest rows"
for rel in "${!IMPORTED[@]}"; do
  if [ ! -r "$APP/$rel" ]; then skip "$rel unreadable by $(id -un) (run with sudo to verify)"; else
    [ "$(sha "$APP/$rel")" = "${IMPORTED[$rel]}" ] && ok "$rel equals the pinned live bytes" || bad "$rel differs from the pinned live bytes"
  fi
  [ "$(awk -v p="$rel" '$2 == p {print $1}' "$MANIFEST")" = "${IMPORTED[$rel]}" ] && ok "$rel manifest row equals the pinned bytes" || bad "$rel manifest row differs"
done

echo "== every file recorded in the manifest still verifies (admin and public trees)"
admin_total=0; admin_ok=0; admin_bad=0; admin_unreadable=0
while read -r row_hash row_path; do
  admin_total=$((admin_total + 1))
  if [ ! -r "$APP/$row_path" ]; then admin_unreadable=$((admin_unreadable + 1)); skip "$row_path unreadable by $(id -un) (root-only file; run with sudo to verify)"; continue; fi
  if [ "$(sha "$APP/$row_path")" = "$row_hash" ]; then admin_ok=$((admin_ok + 1)); else admin_bad=$((admin_bad + 1)); bad "$row_path differs from its manifest row"; fi
done < "$MANIFEST"
[ "$admin_bad" -eq 0 ] && [ "$admin_total" -gt 0 ] && ok "manifest rows: $admin_ok verified, $admin_unreadable unreadable, 0 mismatched (of $admin_total)" || bad "manifest verification failed (total=$admin_total mismatched=$admin_bad)"

echo "== runtime"
py="$(python3 -I -c 'import sys,sqlite3;print("%d.%d.%d sqlite %s" % (sys.version_info[:3] + (sqlite3.sqlite_version,)))' 2>/dev/null)"
case "$py" in 3.14.*) ok "python/sqlite: $py";; *) bad "unexpected python/sqlite: ${py:-none}";; esac
for unit in vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared vibe4you-backup.timer; do
  u="$unit"; case "$u" in *.timer) ;; *) u="$u.service";; esac
  chk "$u is active" systemctl is-active --quiet "$u"
done
[ "$(systemctl show vibe4you-backup.service -p Result --value 2>/dev/null)" = success ] && ok "last backup run Result=success" || bad "last backup run was not success"
[ "$(systemctl show vibe4you-backup.service -p ActiveState --value 2>/dev/null)" = inactive ] && ok "no backup run in progress" || bad "backup service busy"
ss -ltn 2>/dev/null | grep -q '127.0.0.1:8081 ' && ok "admin listens on 127.0.0.1:8081" || bad "admin not listening on 127.0.0.1:8081"
ss -ltn 2>/dev/null | grep -q '127.0.0.1:8080 ' && ok "public listens on 127.0.0.1:8080" || bad "public not listening on 127.0.0.1:8080"
for p in "$APP" /var/backups; do
  free_kb="$(df -Pk "$p" 2>/dev/null | awk 'NR==2{print $4}')"
  [ "${free_kb:-0}" -gt 1048576 ] && ok "free space on $p > 1 GiB" || bad "low free space on $p"
done

echo "INFO  run-admin.sh verifies the WHOLE integrity manifest at every admin start: files and manifest rows must change together"
echo "INFO  the deploy creates no database table: order_month_notes appears with the first saved note"
echo "INFO  no customer, order, payment, product, price or stock record is changed by this deploy"
echo "INFO  the online-payments setting is NOT changed: the deploy records whether Cashfree checkout is enabled and requires the same answer afterwards"
echo "INFO  only the ADMIN service restarts; the public service and the tunnel keep running"
echo "INFO  5 replaced files (admin/order_profit.py, admin/serve.py, admin.js, admin.css, index.html); no file is added"
[ ! -e /run/v4y-monthca.lock ] && ok "no stories release lock present" || bad "release lock present"

echo "== backup hook state (informational)"
case "$(sha "$APP/bin/backup-styledash-data")" in
  e283ae3c2ccd1e4e93b02e5c1cb4dfb31cc3d8c488f5fcb4e3da0b40ec98159a) echo "INFO  installed backup script = original R13 (no Phase 2 hook)";;
  "") skip "installed backup script not readable (root-protected)";;
  *) echo "INFO  installed backup script differs from original R13: $(sha "$APP/bin/backup-styledash-data")";;
esac
[ -d /usr/local/libexec/vibe4you-phase2-backup ] && echo "INFO  trusted Phase 2 backup directory exists" || echo "INFO  trusted Phase 2 backup directory not installed"

if [ "${1:-}" != "" ]; then
  echo "== candidate payload"
  [ "$(sha "$1")" = "$EXPECTED_PAYLOAD_SHA256" ] && ok "payload sha256 equals approved candidate" || bad "payload sha256 differs from $EXPECTED_PAYLOAD_SHA256"
  python3 -I - "$1" <<'PY' && ok "payload members equal the exact allowlist and verify against candidate.sha256" || bad "payload structure/hash verification failed"
import hashlib, sys
from pathlib import PurePosixPath
from zipfile import ZipFile
allow = {
    "candidate.sha256",
    "RELEASE_MANIFEST.json",
    "admin/order_profit.py",
    "admin/serve.py",
    "admin/admin/admin.js",
    "admin/admin/admin.css",
    "admin/admin/index.html"}
with ZipFile(sys.argv[1]) as z:
    names = [i.filename for i in z.infolist()]
    assert len(names) == len(set(names)) and set(names) == allow, "member set mismatch"
    assert not any(PurePosixPath(n).is_absolute() or ".." in PurePosixPath(n).parts or "\\" in n for n in names)
    sums = {l.split("  ", 1)[1]: l.split("  ", 1)[0] for l in z.read("candidate.sha256").decode().splitlines()}
    assert set(sums) == allow - {"candidate.sha256"}, "sum list mismatch"
    for n, h in sums.items():
        assert hashlib.sha256(z.read(n)).hexdigest() == h, n
PY
else
  skip "no payload path given; pass the candidate zip to also verify it"
fi

echo "PREFLIGHT_RESULT pass=$PASS fail=$FAIL skip=$SKIP"
[ "$FAIL" -eq 0 ]
