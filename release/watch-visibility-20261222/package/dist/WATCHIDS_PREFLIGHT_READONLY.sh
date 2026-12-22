#!/usr/bin/env bash
# Vibe4You barcode and model number, watch titles (V4Y-WATCHIDS-20261222): READ-ONLY production preflight.
# Contains ONLY read commands (sha256sum, stat, test, grep, systemctl show/is-active, ss, df, python3 -I -c reading a zip).
# It never writes, restarts, installs or deletes anything and is NOT a deploy script.
# Works unprivileged (root-only checks are reported SKIPPED); run with sudo for the full set.
set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

APP=/opt/vibe4you-production
MANIFEST="$APP/.migration/artifact-files-remediated.sha256"
DATA=/var/lib/vibe4you-production
EXPECTED_MANIFESTS="c7608aab4be995465747f41a547b0b2da976f9f6bc8e4b6018c3af526ccd15f2"
EXPECTED_PAYLOAD_SHA256="7b0ceba5520f1436469166143fd1f5ab1df6827816c9d1927ed5557743f9fffe"
declare -A OLD=(
  [admin/serve.py]="e2a7ac7cd5f8ccad374805658bf3746837a0d340cab57a4916dbb9f00881a879"
  [admin/styledash_shops.py]="8f33776df3c78a7d3a66531103f0785d429c8621aeb5bf3fc6e9df7a96bfb9ea"
  [admin/admin/admin.js]="1b3124e384e91f8ce01fecac0c1dafc850970665c6e589dc7d8ea7ada71be09c"
  [admin/admin/index.html]="7596e55ebce5537cc7b6cbe03746f6f656f12e0e00c2190c7d6232a7488ed949"
  [server/serve.py]="a1a4f46387b4f96bd29b93fd1f9bb2dbf9fb493bf19ef08b54538df9b6f05f66"
  [server/seo_catalog.py]="877957f99f1475025d735a744a329de4ba2f426ab0a3062f1d68d099e3941135"
  [server/styledash_shops.py]="bcca8a1b773aee0c132ab05bbe007d6a418e040e3d511e7597f78fdaa2129516"
  [server/watch_seo_titles.json]="a8852558f80fc34ee88c85f4d0a78c4d632f269d69607d79df01d3bbd113d7db"
)
NEW_ROWS=()
declare -A IMPORTED=(
  [admin/styledash_security.py]="fd2d62e042dbb1605f30ab8adce2fe989336ef25c93d50242ebe88a82d455509"
  [admin/catalog_normalization.py]="e913bbcfed3fb730401d4394496a54f5b05bf30f1e7d0d933ceb4534d5b7d10b"
  [admin/store_categories.py]="1475a2a1c721d9801355dd5a610d8c6b26f47cd2685c75c665de55ef9ac9c66c"
  [admin/styledash_admin.py]="6976c7e4bd101f4f134d603a05cf3ee2411e668362749f6d376de6ab5cb959bf"
  [server/styledash_security.py]="d4f49c7a5f34849a5105fd6f247c77ec13fb16a9e196fa29e354e92110e55ae4"
  [server/catalog_normalization.py]="de318ae192e0d2c799a4c38695349818734fd69043f8d98f2289bf063744eeb3"
  [server/store_categories.py]="2e2a7ba757d1e2b5ea301e8c9295928beea05326ff3a6bad38411d00c38219c4"
  [server/watch_merchant_fields.py]="471389f1edf41eb9ec48c687d41a9feb00269e32bd4dbe1a38ccbb582f41b4c8"
  [server/watch_seo_titles.py]="0aa87f53880ac5a5a4f92b8232f72b342327cd6060e781ffc22383513b92c187"
  [server/merchant_field_edits.json]="2b5b95f808d341674995d7f8cf85e465b93c8ed3d370613f3ca7a928b96caef1"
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
echo "INFO  the deploy adds two empty columns (gtin, mpn) to the product table, tried first on a copy of the fresh backup"
echo "INFO  BOTH services restart: public first, then admin; the tunnel follows the public service"
echo "INFO  8 replaced files (public: serve.py, seo_catalog.py, styledash_shops.py, watch_seo_titles.json; admin: serve.py, styledash_shops.py, admin.js, index.html); nothing added"
[ ! -e /run/v4y-watchids.lock ] && ok "no lock from an earlier run of this release" || bad "release lock present"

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
    "admin/serve.py",
    "admin/styledash_shops.py",
    "admin/admin/admin.js",
    "admin/admin/index.html",
    "server/serve.py",
    "server/seo_catalog.py",
    "server/styledash_shops.py",
    "server/watch_seo_titles.json"}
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
