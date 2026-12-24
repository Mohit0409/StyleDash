#!/usr/bin/env bash
# Vibe4You stories up to 100 (V4Y-STORIES-20261223): READ-ONLY production preflight.
# Contains ONLY read commands (sha256sum, stat, test, grep, systemctl show/is-active, ss, df, python3 -I -c reading a zip).
# It never writes, restarts, installs or deletes anything and is NOT a deploy script.
# Works unprivileged (root-only checks are reported SKIPPED); run with sudo for the full set.
set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

APP=/opt/vibe4you-production
MANIFEST="$APP/.migration/artifact-files-remediated.sha256"
DATA=/var/lib/vibe4you-production
EXPECTED_MANIFESTS="60fdd77efd37ddc465dbb2e9aa52f3d96f6e4710cb19ca0a8223a6adb3b09be0"
EXPECTED_PAYLOAD_SHA256="a7a0f150d8a097d2879647410c55ad777d3d433731a15d84f0a5a7f4c12f7c6d"
declare -A OLD=(
  [admin/serve.py]="710c8e3c14d2ec5b3ec0d6b6e2d87b8aa3e44dd3c6fe14053bcf60546b551905"
  [admin/product_stories.py]="f2a43d30209cb9c42a6767cb428328f82a407f7fa52235205b795f937d0ca379"
  [admin/admin/admin.js]="ce8e58c50e9fd7f30061a60fe9f93e2c1911ef0c191fe9096384c3e2b3638799"
  [admin/admin/index.html]="4e8574b60c21aca2e5c7b96b7a471d9ef46079cc3fd8f7f3678e0b2624ed0558"
  [server/serve.py]="9a92f0a02b3b39287a980d0acbca95d3fa77b12ebc6cb7c91665fdffa91adcd8"
  [server/product_stories.py]="f2a43d30209cb9c42a6767cb428328f82a407f7fa52235205b795f937d0ca379"
  [server/index.html]="314f684359ff550d559a4a79a4cbf04c2f69f0f06d00c626b04d1d61cc46d936"
)
NEW_ROWS=(server/assets/v4y-stories-universal-20261223-r2.js)
declare -A IMPORTED=(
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
echo "INFO  no database change; the new story code is tried first on a read-only copy of the live story list"
echo "INFO  BOTH services restart: public first, then admin; the tunnel follows the public service"
echo "INFO  7 replaced files (public: serve.py, product_stories.py, index.html; admin: serve.py, product_stories.py, admin.js, index.html); 1 added (the new stories script)"
[ ! -e /run/v4y-stories.lock ] && ok "no lock from an earlier run of this release" || bad "release lock present"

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
    "admin/product_stories.py",
    "admin/admin/admin.js",
    "admin/admin/index.html",
    "server/serve.py",
    "server/product_stories.py",
    "server/index.html",
    "server/assets/v4y-stories-universal-20261223-r2.js"}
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
