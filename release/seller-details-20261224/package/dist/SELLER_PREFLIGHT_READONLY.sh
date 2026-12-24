#!/usr/bin/env bash
# Vibe4You: no shop name, address or phone on product pages (V4Y-SELLER-20261224): READ-ONLY production preflight.
# Contains ONLY read commands (sha256sum, stat, test, grep, systemctl show/is-active, ss, df, python3 -I -c reading a zip).
# It never writes, restarts, installs or deletes anything and is NOT a deploy script.
# Works unprivileged (root-only checks are reported SKIPPED); run with sudo for the full set.
set -u
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin" LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

APP=/opt/vibe4you-production
MANIFEST="$APP/.migration/artifact-files-remediated.sha256"
DATA=/var/lib/vibe4you-production
EXPECTED_MANIFESTS="0530dc19336f2f806fd0cea30e17f436d5c9e215f2bc573a6a7a0242cc54c696"
EXPECTED_PAYLOAD_SHA256="f1ea298b1822018e2dc23846f8e72399e75cdc78a93244e9c39223b325e76a7f"
declare -A OLD=(
  [admin/styledash_shops.py]="f1548793c2aa5c075a8662f4a5e1fea8707e6d7ca59495679abda491b8ec9262"
  [server/serve.py]="b057567ae85497b58d9a3b943f79aa1f63a7ede9342e0a4242c03c71da3348e9"
  [server/styledash_shops.py]="73b8a98b5f63b88916206dac40b90a5b5b1c86d3b5df5696a1549f208f4b3010"
  [server/recommendations.py]="76f35f3086a07d9537a6c62acbde35af4787cbb2daa484d5bd9134e9a998df52"
  [server/index.html]="23ac4b4b421f3b82835c6bde7386f98267aeaecf23a637ba780e55180fc6f382"
)
NEW_ROWS=(server/assets/AuthPage-DdPolTCV-v4y-seller-r1.js server/assets/CartDrawer-C-5Jk24c-v4y-seller-r1.js server/assets/Categories-D3F5K7Iz-v4y-seller-r1.js server/assets/Checkout-DmmfmeKk-v4y-seller-r1.js server/assets/Help-CoUxhEzf-v4y-seller-r1.js server/assets/Home-MLk-Vyxe-v4y-seller-r1.js server/assets/NotFound-CJDcyxdR-v4y-seller-r1.js server/assets/Offers-BRa1Xh-o-v4y-seller-r1.js server/assets/OrderSuccess-DuVYT0jB-v4y-seller-r1.js server/assets/OrderTracking-D7tSHMZQ-v4y-seller-r1.js server/assets/Orders-Cn6lwD6k-v4y-seller-r1.js server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-seller-r1.js server/assets/PasswordRecovery-XOXlX37H-v4y-seller-r1.js server/assets/PaymentTestProduct-CrM0dV54-v4y-seller-r1.js server/assets/Privacy-BhC6qJ0h-v4y-seller-r1.js server/assets/ProductCard-qnCHrzMh-v4y-seller-r1.js server/assets/ProductDetail-CvQ_LhJ--v4y-seller-r1.js server/assets/ProductPagination-D112Lo5A-v4y-seller-r1.js server/assets/Products-DSTsw2bW-v4y-seller-r1.js server/assets/Profile-B5Zhrhx3-v4y-seller-r1.js server/assets/Returns-B0TWXGCR-v4y-seller-r1.js server/assets/SEO-DZgr-RBr-v4y-seller-r1.js server/assets/StoreDetail-b161Q6hN-v4y-seller-r1.js server/assets/StoreImage-DwkkglaO-v4y-seller-r1.js server/assets/Stores-DEM_OnT8-v4y-seller-r1.js server/assets/Terms-B1E-Y1qk-v4y-seller-r1.js server/assets/VendorOnboarding-BsmUPytx-v4y-seller-r1.js server/assets/Wishlist-DoTTiRsZ-v4y-seller-r1.js server/assets/arrow-right-DhLnpMvV-v4y-seller-r1.js server/assets/categories-C-uMYXyt-v4y-seller-r1.js server/assets/chevron-left-Ce9od1i3-v4y-seller-r1.js server/assets/chevron-right-BBZulVyo-v4y-seller-r1.js server/assets/circle-check-94cP9Asr-v4y-seller-r1.js server/assets/circle-check-big-YxfPTOvn-v4y-seller-r1.js server/assets/circle-x-D-PISaFi-v4y-seller-r1.js server/assets/clock-3-DqLyMaZJ-v4y-seller-r1.js server/assets/delivery-request-view-v4y-seller-r1.css server/assets/delivery-request-view-v4y-seller-r1.js server/assets/deliveryRequestApi-CZpm9t97-v4y-seller-r1.js server/assets/firebaseClient-B8Q2FPL--v4y-seller-r1.js server/assets/index-MMTPd8z_-v4y-seller-r1.js server/assets/map-pin-l8Oy_Rp3-v4y-seller-r1.js server/assets/navigation-CO5d9oN5-v4y-seller-r1.js server/assets/package-BUraWBKW-v4y-seller-r1.js server/assets/paymentApi-P94e14Sf-v4y-seller-r1.js server/assets/plus-Br5X9t6--v4y-seller-r1.js server/assets/product-stories-bc220500-v4y-seller-r1.js server/assets/products-DDTJzgQ3-v4y-seller-r1.js server/assets/rotate-ccw-DQL9F9zB-v4y-seller-r1.js server/assets/save-Bzq3yNjr-v4y-seller-r1.js server/assets/star-DRsAYDnG-v4y-seller-r1.js server/assets/tag-DASHTBgF-v4y-seller-r1.js server/assets/trash-2-Bcyafx5t-v4y-seller-r1.js server/assets/triangle-alert-CyYC8VH9-v4y-seller-r1.js server/assets/truck-CCwIHnPl-v4y-seller-r1.js server/assets/useProductPagination-DQRotuP9-v4y-seller-r1.js server/assets/v4y-deals-20261224-r1.js)
declare -A IMPORTED=(
  [admin/serve.py]="3c28fb84b1a283390c417681f46273b7c28bed116f29ce832160e1d000a2328b"
  [admin/styledash_reviews.py]="0484fc9caf1bade4b1e02d06b316a82e4313e721abae0b79aa1fc10c344b2a50"
  [admin/styledash_security.py]="fd2d62e042dbb1605f30ab8adce2fe989336ef25c93d50242ebe88a82d455509"
  [admin/catalog_normalization.py]="e913bbcfed3fb730401d4394496a54f5b05bf30f1e7d0d933ceb4534d5b7d10b"
  [admin/store_categories.py]="1475a2a1c721d9801355dd5a610d8c6b26f47cd2685c75c665de55ef9ac9c66c"
  [admin/styledash_admin.py]="6976c7e4bd101f4f134d603a05cf3ee2411e668362749f6d376de6ab5cb959bf"
  [admin/shop_gst.py]="ed0ec8cd6157c1ff0404b31b5894f41d5a837d46d9e20b56fb1151f57f3961d1"
  [admin/product_stories.py]="3b06a9cc2c862f0aa0ee3dbed6f90166e7a212e3bbbb39aeddf69ecabd1b210f"
  [server/styledash_reviews.py]="0484fc9caf1bade4b1e02d06b316a82e4313e721abae0b79aa1fc10c344b2a50"
  [server/styledash_security.py]="d4f49c7a5f34849a5105fd6f247c77ec13fb16a9e196fa29e354e92110e55ae4"
  [server/catalog_normalization.py]="de318ae192e0d2c799a4c38695349818734fd69043f8d98f2289bf063744eeb3"
  [server/store_categories.py]="2e2a7ba757d1e2b5ea301e8c9295928beea05326ff3a6bad38411d00c38219c4"
  [server/seo_catalog.py]="bce8875d48126c266bfc7668f13ac15609f236836591016b1afbfda0d62cc47f"
  [server/watch_seo_titles.json]="2164ffb517ab4a0d4f68918d8ed95d3f5d3873d3cdeb02c84c8ba06d7049a761"
  [server/watch_merchant_fields.py]="471389f1edf41eb9ec48c687d41a9feb00269e32bd4dbe1a38ccbb582f41b4c8"
  [server/watch_seo_titles.py]="0aa87f53880ac5a5a4f92b8232f72b342327cd6060e781ffc22383513b92c187"
  [server/merchant_field_edits.json]="2b5b95f808d341674995d7f8cf85e465b93c8ed3d370613f3ca7a928b96caef1"
  [server/shop_gst.py]="ed0ec8cd6157c1ff0404b31b5894f41d5a837d46d9e20b56fb1151f57f3961d1"
  [server/product_stories.py]="3b06a9cc2c862f0aa0ee3dbed6f90166e7a212e3bbbb39aeddf69ecabd1b210f"
  [server/assets/v4y-stories-universal-20261223-r2.js]="cd2cd5e43f645c9f27167495076f67b92d04d94e5e5b56a86783a74bd9e8d341"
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
echo "INFO  the deploy changes NO table, row or setting; the new code is tried first on a copy of the fresh backup"
echo "INFO  BOTH services restart: public first, then admin; the tunnel follows the public service"
echo "INFO  5 replaced files (public: serve.py, styledash_shops.py, recommendations.py, index.html; admin: styledash_shops.py); 57 shop page files added (the old ones stay)"
[ ! -e /run/v4y-seller.lock ] && ok "no lock from an earlier run of this release" || bad "release lock present"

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
    "admin/styledash_shops.py",
    "server/serve.py",
    "server/styledash_shops.py",
    "server/recommendations.py",
    "server/index.html",
    "server/assets/AuthPage-DdPolTCV-v4y-seller-r1.js",
    "server/assets/CartDrawer-C-5Jk24c-v4y-seller-r1.js",
    "server/assets/Categories-D3F5K7Iz-v4y-seller-r1.js",
    "server/assets/Checkout-DmmfmeKk-v4y-seller-r1.js",
    "server/assets/Help-CoUxhEzf-v4y-seller-r1.js",
    "server/assets/Home-MLk-Vyxe-v4y-seller-r1.js",
    "server/assets/NotFound-CJDcyxdR-v4y-seller-r1.js",
    "server/assets/Offers-BRa1Xh-o-v4y-seller-r1.js",
    "server/assets/OrderSuccess-DuVYT0jB-v4y-seller-r1.js",
    "server/assets/OrderTracking-D7tSHMZQ-v4y-seller-r1.js",
    "server/assets/Orders-Cn6lwD6k-v4y-seller-r1.js",
    "server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-seller-r1.js",
    "server/assets/PasswordRecovery-XOXlX37H-v4y-seller-r1.js",
    "server/assets/PaymentTestProduct-CrM0dV54-v4y-seller-r1.js",
    "server/assets/Privacy-BhC6qJ0h-v4y-seller-r1.js",
    "server/assets/ProductCard-qnCHrzMh-v4y-seller-r1.js",
    "server/assets/ProductDetail-CvQ_LhJ--v4y-seller-r1.js",
    "server/assets/ProductPagination-D112Lo5A-v4y-seller-r1.js",
    "server/assets/Products-DSTsw2bW-v4y-seller-r1.js",
    "server/assets/Profile-B5Zhrhx3-v4y-seller-r1.js",
    "server/assets/Returns-B0TWXGCR-v4y-seller-r1.js",
    "server/assets/SEO-DZgr-RBr-v4y-seller-r1.js",
    "server/assets/StoreDetail-b161Q6hN-v4y-seller-r1.js",
    "server/assets/StoreImage-DwkkglaO-v4y-seller-r1.js",
    "server/assets/Stores-DEM_OnT8-v4y-seller-r1.js",
    "server/assets/Terms-B1E-Y1qk-v4y-seller-r1.js",
    "server/assets/VendorOnboarding-BsmUPytx-v4y-seller-r1.js",
    "server/assets/Wishlist-DoTTiRsZ-v4y-seller-r1.js",
    "server/assets/arrow-right-DhLnpMvV-v4y-seller-r1.js",
    "server/assets/categories-C-uMYXyt-v4y-seller-r1.js",
    "server/assets/chevron-left-Ce9od1i3-v4y-seller-r1.js",
    "server/assets/chevron-right-BBZulVyo-v4y-seller-r1.js",
    "server/assets/circle-check-94cP9Asr-v4y-seller-r1.js",
    "server/assets/circle-check-big-YxfPTOvn-v4y-seller-r1.js",
    "server/assets/circle-x-D-PISaFi-v4y-seller-r1.js",
    "server/assets/clock-3-DqLyMaZJ-v4y-seller-r1.js",
    "server/assets/delivery-request-view-v4y-seller-r1.css",
    "server/assets/delivery-request-view-v4y-seller-r1.js",
    "server/assets/deliveryRequestApi-CZpm9t97-v4y-seller-r1.js",
    "server/assets/firebaseClient-B8Q2FPL--v4y-seller-r1.js",
    "server/assets/index-MMTPd8z_-v4y-seller-r1.js",
    "server/assets/map-pin-l8Oy_Rp3-v4y-seller-r1.js",
    "server/assets/navigation-CO5d9oN5-v4y-seller-r1.js",
    "server/assets/package-BUraWBKW-v4y-seller-r1.js",
    "server/assets/paymentApi-P94e14Sf-v4y-seller-r1.js",
    "server/assets/plus-Br5X9t6--v4y-seller-r1.js",
    "server/assets/product-stories-bc220500-v4y-seller-r1.js",
    "server/assets/products-DDTJzgQ3-v4y-seller-r1.js",
    "server/assets/rotate-ccw-DQL9F9zB-v4y-seller-r1.js",
    "server/assets/save-Bzq3yNjr-v4y-seller-r1.js",
    "server/assets/star-DRsAYDnG-v4y-seller-r1.js",
    "server/assets/tag-DASHTBgF-v4y-seller-r1.js",
    "server/assets/trash-2-Bcyafx5t-v4y-seller-r1.js",
    "server/assets/triangle-alert-CyYC8VH9-v4y-seller-r1.js",
    "server/assets/truck-CCwIHnPl-v4y-seller-r1.js",
    "server/assets/useProductPagination-DQRotuP9-v4y-seller-r1.js",
    "server/assets/v4y-deals-20261224-r1.js"}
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
