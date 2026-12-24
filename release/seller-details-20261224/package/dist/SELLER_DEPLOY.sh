#!/usr/bin/env bash
# Vibe4You: no shop name, address or phone on product pages (V4Y-SELLER-20261224): guarded deploy and rollback.
# Derived by exact-match edits from the 23 December trust release script. Installs on top of that release (manifest 0530dc19).
# Replaces 5 files with their manifest rows: public serve.py, styledash_shops.py, recommendations.py and index.html; admin
# styledash_shops.py. ADDS 57 files (the 56 shop page files renamed to *-v4y-seller-r1.* and the new Deals overlay). The old files stay,
# so an open browser tab keeps working and a rollback only has to put the old index.html back.
# BOTH services restart: public first, then admin. The tunnel restarts with the public service and is also started explicitly
# afterwards, so a rollback after a crashed public service cannot leave the tunnel down.
# CODE ONLY: no table, column, product, order, review or setting is created, changed or deleted. The new code is first tried on a
# COPY of the fresh backup. A rollback restores code only.
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
# Run only with the owner's exact "RELEASE APPROVED <payload sha256>" phrase typed by the owner at the prompt.
set -Eeuo pipefail
umask 077
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

readonly EXPECTED_PAYLOAD_SHA256="f1ea298b1822018e2dc23846f8e72399e75cdc78a93244e9c39223b325e76a7f"
readonly EXPECTED_PREFLIGHT_SHA256="f2f081b8738c2843becc73ce609d2175d5bea526cddeaef980bd6d64f69646e3"
readonly EXPECTED_NEW_MANIFEST="375e33adc5de36bdf109978ddba9019bc73f4941680a3601faeef814b3c7f72f"
readonly APP_ROOT="/opt/vibe4you-production"
readonly DATA_ROOT="/var/lib/vibe4you-production"
readonly BACKUP_ROOT="/var/backups/vibe4you-production/data"
readonly SNAPSHOT_ROOT="/var/backups/vibe4you-production/release-snapshots"
readonly MANIFEST="$APP_ROOT/.migration/artifact-files-remediated.sha256"
readonly LOCK_DIR="/run/v4y-seller.lock"
readonly SELF_HEAL_LOCK="/tmp/vibe4you-self-heal.lock"
readonly ADMIN_UNIT="vibe4you-production-admin.service"
readonly PUBLIC_UNIT="vibe4you-production-public.service"
readonly TUNNEL_UNIT="vibe4you-cloudflared.service"
# The one live manifest this release may be installed on.
readonly KNOWN_MANIFESTS=("0530dc19336f2f806fd0cea30e17f436d5c9e215f2bc573a6a7a0242cc54c696")
OLD_MANIFEST_SHA256=""
readonly REPLACED=(admin/styledash_shops.py server/serve.py server/styledash_shops.py server/recommendations.py server/index.html)
readonly ADDED=(server/assets/AuthPage-DdPolTCV-v4y-seller-r1.js server/assets/CartDrawer-C-5Jk24c-v4y-seller-r1.js server/assets/Categories-D3F5K7Iz-v4y-seller-r1.js server/assets/Checkout-DmmfmeKk-v4y-seller-r1.js server/assets/Help-CoUxhEzf-v4y-seller-r1.js server/assets/Home-MLk-Vyxe-v4y-seller-r1.js server/assets/NotFound-CJDcyxdR-v4y-seller-r1.js server/assets/Offers-BRa1Xh-o-v4y-seller-r1.js server/assets/OrderSuccess-DuVYT0jB-v4y-seller-r1.js server/assets/OrderTracking-D7tSHMZQ-v4y-seller-r1.js server/assets/Orders-Cn6lwD6k-v4y-seller-r1.js server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-seller-r1.js server/assets/PasswordRecovery-XOXlX37H-v4y-seller-r1.js server/assets/PaymentTestProduct-CrM0dV54-v4y-seller-r1.js server/assets/Privacy-BhC6qJ0h-v4y-seller-r1.js server/assets/ProductCard-qnCHrzMh-v4y-seller-r1.js server/assets/ProductDetail-CvQ_LhJ--v4y-seller-r1.js server/assets/ProductPagination-D112Lo5A-v4y-seller-r1.js server/assets/Products-DSTsw2bW-v4y-seller-r1.js server/assets/Profile-B5Zhrhx3-v4y-seller-r1.js server/assets/Returns-B0TWXGCR-v4y-seller-r1.js server/assets/SEO-DZgr-RBr-v4y-seller-r1.js server/assets/StoreDetail-b161Q6hN-v4y-seller-r1.js server/assets/StoreImage-DwkkglaO-v4y-seller-r1.js server/assets/Stores-DEM_OnT8-v4y-seller-r1.js server/assets/Terms-B1E-Y1qk-v4y-seller-r1.js server/assets/VendorOnboarding-BsmUPytx-v4y-seller-r1.js server/assets/Wishlist-DoTTiRsZ-v4y-seller-r1.js server/assets/arrow-right-DhLnpMvV-v4y-seller-r1.js server/assets/categories-C-uMYXyt-v4y-seller-r1.js server/assets/chevron-left-Ce9od1i3-v4y-seller-r1.js server/assets/chevron-right-BBZulVyo-v4y-seller-r1.js server/assets/circle-check-94cP9Asr-v4y-seller-r1.js server/assets/circle-check-big-YxfPTOvn-v4y-seller-r1.js server/assets/circle-x-D-PISaFi-v4y-seller-r1.js server/assets/clock-3-DqLyMaZJ-v4y-seller-r1.js server/assets/delivery-request-view-v4y-seller-r1.css server/assets/delivery-request-view-v4y-seller-r1.js server/assets/deliveryRequestApi-CZpm9t97-v4y-seller-r1.js server/assets/firebaseClient-B8Q2FPL--v4y-seller-r1.js server/assets/index-MMTPd8z_-v4y-seller-r1.js server/assets/map-pin-l8Oy_Rp3-v4y-seller-r1.js server/assets/navigation-CO5d9oN5-v4y-seller-r1.js server/assets/package-BUraWBKW-v4y-seller-r1.js server/assets/paymentApi-P94e14Sf-v4y-seller-r1.js server/assets/plus-Br5X9t6--v4y-seller-r1.js server/assets/product-stories-bc220500-v4y-seller-r1.js server/assets/products-DDTJzgQ3-v4y-seller-r1.js server/assets/rotate-ccw-DQL9F9zB-v4y-seller-r1.js server/assets/save-Bzq3yNjr-v4y-seller-r1.js server/assets/star-DRsAYDnG-v4y-seller-r1.js server/assets/tag-DASHTBgF-v4y-seller-r1.js server/assets/trash-2-Bcyafx5t-v4y-seller-r1.js server/assets/triangle-alert-CyYC8VH9-v4y-seller-r1.js server/assets/truck-CCwIHnPl-v4y-seller-r1.js server/assets/useProductPagination-DQRotuP9-v4y-seller-r1.js server/assets/v4y-deals-20261224-r1.js)
declare -A OLD=(
  [admin/styledash_shops.py]="f1548793c2aa5c075a8662f4a5e1fea8707e6d7ca59495679abda491b8ec9262"
  [server/serve.py]="b057567ae85497b58d9a3b943f79aa1f63a7ede9342e0a4242c03c71da3348e9"
  [server/styledash_shops.py]="73b8a98b5f63b88916206dac40b90a5b5b1c86d3b5df5696a1549f208f4b3010"
  [server/recommendations.py]="76f35f3086a07d9537a6c62acbde35af4787cbb2daa484d5bd9134e9a998df52"
  [server/index.html]="23ac4b4b421f3b82835c6bde7386f98267aeaecf23a637ba780e55180fc6f382"
)
declare -A NEW=(
  [server/serve.py]="b3dece746cdecf5a3396340bad95aa67d4a108550ca8fdc1a7b53b599bf16a3f"
  [server/styledash_shops.py]="bf11318224627494c0117eaefd5e8559e9c303aeccf0b3221b1b87460f0f739b"
  [server/recommendations.py]="7358cbcb3fcaf0d7ddda6d96fb0ee3fed939f0f03d51fee1a07b05623d19f3cf"
  [admin/styledash_shops.py]="5adf2e70d420143ba4d0235f8403a9250acc9fd9927d7e17611fdba51ca15a45"
  [server/assets/AuthPage-DdPolTCV-v4y-seller-r1.js]="b73cd856305642abe6baa7456d1d5b31d79c169941af98e10bc2930dd0c1a13f"
  [server/assets/CartDrawer-C-5Jk24c-v4y-seller-r1.js]="56fa3607ed39a5e8592472bfaa8ed00bc42812e903b9c1f89e6f40cd5b443a0d"
  [server/assets/Categories-D3F5K7Iz-v4y-seller-r1.js]="d635461e3a45e7c21366b993c3fb58fbdfb4d76dec488f00acb29c42f5e540f3"
  [server/assets/Checkout-DmmfmeKk-v4y-seller-r1.js]="81bdee2d79f135f9221256a0742a4f53cbba6cb34a20271eacaf60ed08afe959"
  [server/assets/Help-CoUxhEzf-v4y-seller-r1.js]="8f041803f771f14864ea27247347724395c50e2725341f6b20a078f4aae26026"
  [server/assets/Home-MLk-Vyxe-v4y-seller-r1.js]="d2d59a36e366caa6b56656823195f8b63a19676c25fa4877ff5b4e54b5ab3f43"
  [server/assets/NotFound-CJDcyxdR-v4y-seller-r1.js]="2dd5468937bf9a55fed05070272136de767c9deadfedb80ae901d4eb55663d42"
  [server/assets/Offers-BRa1Xh-o-v4y-seller-r1.js]="ef899589e4c9eed40dcbd0ef9d353cdac751d6c20fe3178d76a7af4c030410b0"
  [server/assets/OrderSuccess-DuVYT0jB-v4y-seller-r1.js]="c68257779358496deffe3e03dc58cf659ade5ff64ab2506c10c0db03a372a1e1"
  [server/assets/OrderTracking-D7tSHMZQ-v4y-seller-r1.js]="3a3c41cf3c261a052509e7c2be8769c5912a3ebad60e092786741cbb12c6435c"
  [server/assets/Orders-Cn6lwD6k-v4y-seller-r1.js]="80c1eb46c220be3ceb7f5b49225eee4a04c3a71b37de81088c37e137d2d912b6"
  [server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-seller-r1.js]="8678ae698929c13525ac7d8936d74a9d57a43a5c25858854b61a443276aeb121"
  [server/assets/PasswordRecovery-XOXlX37H-v4y-seller-r1.js]="d1e23cc798d44800a122cb9c623ca4658075b5c9efc10ee9fa56e4faadaaad02"
  [server/assets/PaymentTestProduct-CrM0dV54-v4y-seller-r1.js]="0b8b0388fe744c23cca481806924cad6f1da65af2b0f16a61a6daa9b1410be87"
  [server/assets/Privacy-BhC6qJ0h-v4y-seller-r1.js]="97f3a079bc3a5302db7093012c841edc41145106bbb1aa432de70779e318062a"
  [server/assets/ProductCard-qnCHrzMh-v4y-seller-r1.js]="d48252ef4a2d21056f470958f0555ad3960fdcf43d381a92b09dc03fca257201"
  [server/assets/ProductDetail-CvQ_LhJ--v4y-seller-r1.js]="dcff5b61dcfdcecb87fabac3960d4fbc08cf1815ab01b697036bfd7bb17fcc8e"
  [server/assets/ProductPagination-D112Lo5A-v4y-seller-r1.js]="ed6250ae870f0db54ddf7920ae5c37c28a17448d7a04913fc2d32969f0567c58"
  [server/assets/Products-DSTsw2bW-v4y-seller-r1.js]="729236543396d27c862f466c2265b378942b220b3d3bfe0a004f7dd4c1731540"
  [server/assets/Profile-B5Zhrhx3-v4y-seller-r1.js]="1cc3ef79706d748a7a26ccb2d92f41c59becff5a6d3403b58f47e775d4e9f5ad"
  [server/assets/Returns-B0TWXGCR-v4y-seller-r1.js]="70347f142a563e88f9fd78ddb128ffa3b462f35fb4e3cc40b7348df714590435"
  [server/assets/SEO-DZgr-RBr-v4y-seller-r1.js]="fa07644fd6e093d1874f41634ef149fbb286267fb320ba78883a2ac025a3306a"
  [server/assets/StoreDetail-b161Q6hN-v4y-seller-r1.js]="e8b200e860fbb025627fdc06140dd841a69d4981e9db84550a6b83fa8e38df3a"
  [server/assets/StoreImage-DwkkglaO-v4y-seller-r1.js]="d04a98840e31e3e4f2cf8f21d67712da6a5031e5cdeeebefd783500ae68b3058"
  [server/assets/Stores-DEM_OnT8-v4y-seller-r1.js]="2a68fdfddfd2ea31d8fdf6452746cb8670731790c10c7ac7409b9f63cf96df41"
  [server/assets/Terms-B1E-Y1qk-v4y-seller-r1.js]="a63ee87c220341425f7b2fe2a9a5343bc1ea4c95e620ceb87064939d6bdf42d0"
  [server/assets/VendorOnboarding-BsmUPytx-v4y-seller-r1.js]="8cf9dacde1f6fad8d759185fe2e4388879da318bd9962ac2b5634fb17b9e9b21"
  [server/assets/Wishlist-DoTTiRsZ-v4y-seller-r1.js]="b870ae5a7a4fb7afea18bf5b4573a3ca54efc9ef7632ccd2921318989d618c12"
  [server/assets/arrow-right-DhLnpMvV-v4y-seller-r1.js]="f7025b53889e48ca4902b9a9ce37bbf201506182cf4122a1e9aab8a2062ab5dd"
  [server/assets/categories-C-uMYXyt-v4y-seller-r1.js]="1f4119c9be577af065e0f936d074c28e6aed7be3914552ccc7e90259f2fc9174"
  [server/assets/chevron-left-Ce9od1i3-v4y-seller-r1.js]="7efeeb6b9d4005237d969c66b5172f25b8f3125c61365241bbd504ee8f8c60e9"
  [server/assets/chevron-right-BBZulVyo-v4y-seller-r1.js]="8232185648190c98f1561b6d20a8f7569744938e79f256e7fc170da45215c57d"
  [server/assets/circle-check-94cP9Asr-v4y-seller-r1.js]="100b4ce2826235d34aaeee66397d938e0d6e6153ce664de1a34cd7fb4be207d9"
  [server/assets/circle-check-big-YxfPTOvn-v4y-seller-r1.js]="c770f9e43b313649fa1e265c61a9c7b826ac20fb41dea87bb6bfd33d043bdb04"
  [server/assets/circle-x-D-PISaFi-v4y-seller-r1.js]="2342b2ffd6514af9b062deafb0866c9a141488c7204fc4ed56e2ebfee6f4011f"
  [server/assets/clock-3-DqLyMaZJ-v4y-seller-r1.js]="09060da96600d07333dc241aea5676eeeb72dbb89eaf1b330d0f9112c77c5724"
  [server/assets/delivery-request-view-v4y-seller-r1.css]="56694adb646a21e0d26befab3d441748111a431c5f2354ba027427ed2e8ca55a"
  [server/assets/delivery-request-view-v4y-seller-r1.js]="d40aabeaafd8dd6fe0e5cfcb5a99d014592c8e6210a714db3dc9c6055882af96"
  [server/assets/deliveryRequestApi-CZpm9t97-v4y-seller-r1.js]="9d004ed11f8970a533030769faf7a20ac15eb77491e0353301b9e6bd4a0772c4"
  [server/assets/firebaseClient-B8Q2FPL--v4y-seller-r1.js]="e9912cda8c8aa7631961f380f2adb4f5aadd99a3a0d8112ee9f0563aef4793ed"
  [server/assets/index-MMTPd8z_-v4y-seller-r1.js]="7e9f3c110c7d33c71960a438fe19f1614ebf93fcfff6c169217a178b6fd7c497"
  [server/assets/map-pin-l8Oy_Rp3-v4y-seller-r1.js]="70adefbada2ddc3c1b7c5f1aafda4be9abf52b518e4240ccace18040c0381fd0"
  [server/assets/navigation-CO5d9oN5-v4y-seller-r1.js]="26d676ee3edd2ad2347f37b39f737908e4a94afb9795503eb644a100275d8a3d"
  [server/assets/package-BUraWBKW-v4y-seller-r1.js]="8a4bb7a10a7e8508d08792865d4b7021cf29963e4c44b9f60adb4fb7595c7244"
  [server/assets/paymentApi-P94e14Sf-v4y-seller-r1.js]="e1c82785173ba7685a2c50b969e45dc7c98337f21e1caab82331a561e2ecb1d4"
  [server/assets/plus-Br5X9t6--v4y-seller-r1.js]="0cf3548d7c0ee6b646962be26fb1684e6207be10488e924372fe5050dba9f656"
  [server/assets/product-stories-bc220500-v4y-seller-r1.js]="60057b9d953d3b5244b893a2c311bc44549d30e852a49f4b693b89456278b011"
  [server/assets/products-DDTJzgQ3-v4y-seller-r1.js]="3dde1684d963cb3c59d3d2f4cc8e7ee8f5624e1db56eaa69d708add47aca5bac"
  [server/assets/rotate-ccw-DQL9F9zB-v4y-seller-r1.js]="0070b1b1ecb075d832c9ee9c3d4ab2355dead4c329685bc4f1d67e608b78b2dd"
  [server/assets/save-Bzq3yNjr-v4y-seller-r1.js]="bcfd26ce947df6a85f29109b943b150c1879d97ebc502f3b9df75eea36715345"
  [server/assets/star-DRsAYDnG-v4y-seller-r1.js]="b935fcb335994ea06642c7d37376ce8a3b49a1d5f2345b5181e44574db50ed9e"
  [server/assets/tag-DASHTBgF-v4y-seller-r1.js]="5770464eb70135f0a0b6f69c09d6c55f1e2f8dd7380bd21696eadf80bd244b5b"
  [server/assets/trash-2-Bcyafx5t-v4y-seller-r1.js]="fb2f5f5ed3f1aa7ea0cddb26c8837969529653825b1844d754a4f60ed232f328"
  [server/assets/triangle-alert-CyYC8VH9-v4y-seller-r1.js]="dcf1e1be0f89d98294a128556cc34071eea39dd98b6055c7130b3c6967353d17"
  [server/assets/truck-CCwIHnPl-v4y-seller-r1.js]="5e9457b74c6be0424d59cb28377533274985190d1f87d0533de057471aaab4d8"
  [server/assets/useProductPagination-DQRotuP9-v4y-seller-r1.js]="7235cd8144727216268af2789249362ee27496601a4b803195299f4e9d8c6ef7"
  [server/assets/v4y-deals-20261224-r1.js]="d42d97c42f70533e781b93eb27f6bdd79266cfb1526129d8cce8f01bb7c4baf1"
  [server/index.html]="f32c373f9abcda2eea73b97a82656d2d04f3ccffb777c32890478c629ea5576e"
)
declare -A UNCHANGED=(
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

die() { printf 'SELLER_DEPLOY_FAIL: %s\n' "$*" >&2; return 1; }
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
  printf 'SELLER_ISOLATION_FAIL unit=%s active_state=%s\n' "$unit" "$state" >&2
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
# SELLER r2: the tunnel unit follows the public service, but starting a STOPPED or FAILED public service does NOT start the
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
Prints one SELLER_DATA_CHECK=... line (counts and table names only, never record contents or keys).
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
        print("SELLER_DATA_CHECK=FAIL " + "; ".join(problems))
        return False
    print(f"SELLER_DATA_CHECK=OK records_checked={checked} records_lost=0 records_added={added} content_edited_in={','.join(edited) or 'nothing'}")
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
  snapshot="$SNAPSHOT_ROOT/v4y-seller-$stamp"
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
replaced = {"admin/styledash_shops.py": "f1548793c2aa5c075a8662f4a5e1fea8707e6d7ca59495679abda491b8ec9262", "server/serve.py": "b057567ae85497b58d9a3b943f79aa1f63a7ede9342e0a4242c03c71da3348e9", "server/styledash_shops.py": "73b8a98b5f63b88916206dac40b90a5b5b1c86d3b5df5696a1549f208f4b3010", "server/recommendations.py": "76f35f3086a07d9537a6c62acbde35af4787cbb2daa484d5bd9134e9a998df52", "server/index.html": "23ac4b4b421f3b82835c6bde7386f98267aeaecf23a637ba780e55180fc6f382"}
added = ["server/assets/AuthPage-DdPolTCV-v4y-seller-r1.js", "server/assets/CartDrawer-C-5Jk24c-v4y-seller-r1.js", "server/assets/Categories-D3F5K7Iz-v4y-seller-r1.js", "server/assets/Checkout-DmmfmeKk-v4y-seller-r1.js", "server/assets/Help-CoUxhEzf-v4y-seller-r1.js", "server/assets/Home-MLk-Vyxe-v4y-seller-r1.js", "server/assets/NotFound-CJDcyxdR-v4y-seller-r1.js", "server/assets/Offers-BRa1Xh-o-v4y-seller-r1.js", "server/assets/OrderSuccess-DuVYT0jB-v4y-seller-r1.js", "server/assets/OrderTracking-D7tSHMZQ-v4y-seller-r1.js", "server/assets/Orders-Cn6lwD6k-v4y-seller-r1.js", "server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-seller-r1.js", "server/assets/PasswordRecovery-XOXlX37H-v4y-seller-r1.js", "server/assets/PaymentTestProduct-CrM0dV54-v4y-seller-r1.js", "server/assets/Privacy-BhC6qJ0h-v4y-seller-r1.js", "server/assets/ProductCard-qnCHrzMh-v4y-seller-r1.js", "server/assets/ProductDetail-CvQ_LhJ--v4y-seller-r1.js", "server/assets/ProductPagination-D112Lo5A-v4y-seller-r1.js", "server/assets/Products-DSTsw2bW-v4y-seller-r1.js", "server/assets/Profile-B5Zhrhx3-v4y-seller-r1.js", "server/assets/Returns-B0TWXGCR-v4y-seller-r1.js", "server/assets/SEO-DZgr-RBr-v4y-seller-r1.js", "server/assets/StoreDetail-b161Q6hN-v4y-seller-r1.js", "server/assets/StoreImage-DwkkglaO-v4y-seller-r1.js", "server/assets/Stores-DEM_OnT8-v4y-seller-r1.js", "server/assets/Terms-B1E-Y1qk-v4y-seller-r1.js", "server/assets/VendorOnboarding-BsmUPytx-v4y-seller-r1.js", "server/assets/Wishlist-DoTTiRsZ-v4y-seller-r1.js", "server/assets/arrow-right-DhLnpMvV-v4y-seller-r1.js", "server/assets/categories-C-uMYXyt-v4y-seller-r1.js", "server/assets/chevron-left-Ce9od1i3-v4y-seller-r1.js", "server/assets/chevron-right-BBZulVyo-v4y-seller-r1.js", "server/assets/circle-check-94cP9Asr-v4y-seller-r1.js", "server/assets/circle-check-big-YxfPTOvn-v4y-seller-r1.js", "server/assets/circle-x-D-PISaFi-v4y-seller-r1.js", "server/assets/clock-3-DqLyMaZJ-v4y-seller-r1.js", "server/assets/delivery-request-view-v4y-seller-r1.css", "server/assets/delivery-request-view-v4y-seller-r1.js", "server/assets/deliveryRequestApi-CZpm9t97-v4y-seller-r1.js", "server/assets/firebaseClient-B8Q2FPL--v4y-seller-r1.js", "server/assets/index-MMTPd8z_-v4y-seller-r1.js", "server/assets/map-pin-l8Oy_Rp3-v4y-seller-r1.js", "server/assets/navigation-CO5d9oN5-v4y-seller-r1.js", "server/assets/package-BUraWBKW-v4y-seller-r1.js", "server/assets/paymentApi-P94e14Sf-v4y-seller-r1.js", "server/assets/plus-Br5X9t6--v4y-seller-r1.js", "server/assets/product-stories-bc220500-v4y-seller-r1.js", "server/assets/products-DDTJzgQ3-v4y-seller-r1.js", "server/assets/rotate-ccw-DQL9F9zB-v4y-seller-r1.js", "server/assets/save-Bzq3yNjr-v4y-seller-r1.js", "server/assets/star-DRsAYDnG-v4y-seller-r1.js", "server/assets/tag-DASHTBgF-v4y-seller-r1.js", "server/assets/trash-2-Bcyafx5t-v4y-seller-r1.js", "server/assets/triangle-alert-CyYC8VH9-v4y-seller-r1.js", "server/assets/truck-CCwIHnPl-v4y-seller-r1.js", "server/assets/useProductPagination-DQRotuP9-v4y-seller-r1.js", "server/assets/v4y-deals-20261224-r1.js"]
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
  python3 -I - "$extracted" "index-MMTPd8z_-v4y-seller-r1.js" <<'PY' || { printf 'SELLER_IMPORT_CHECK=FAIL the new shop page files are not consistent\n' >&2; return 1; }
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
reference_check_candidate() {
  local relative
  # The new code reads the live GST module, and these live pages and files stay as they are. Reads only.
  for relative in "${!UNCHANGED[@]}"; do
    [ "$(sha "$APP_ROOT/$relative")" = "${UNCHANGED[$relative]}" ] || { printf 'SELLER_REFERENCE_CHECK=FAIL %s is not the pinned live file\n' "$relative" >&2; return 1; }
  done
  printf 'SELLER_REFERENCE_CHECK=OK\n'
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
  printf 'SELLER_POSTCHECK_FAILED %s: %s\n' "$number" "$what" >&2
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
  grep -q -- "src=\"/assets/index-MMTPd8z_-v4y-seller-r1.js\"" <<<"$(curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/ 2>/dev/null)" || { printf 'SELLER_POSTCHECK_FAILED: the home page does not load the new main script\n' >&2; return 1; }
  for relative in "${ADDED[@]}"; do
    case "$relative" in server/assets/*) ;; *) continue ;; esac
    [ "$(public_hash "/${relative#server/}")" = "${NEW[$relative]}" ] || { printf 'SELLER_POSTCHECK_FAILED: %s is not served as released\n' "$relative" >&2; return 1; }
  done
}
private_files_stay_private() {
  local relative
  for relative in watch_seo_titles.json merchant_field_edits.json watch_seo_titles.py seo_catalog.py styledash_shops.py styledash_reviews.py; do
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
  pc 3 "the trust-info route did not answer 401 without a session" wait_code 401 -X PATCH -H 'Origin: http://127.0.0.1:8081' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8081/api/admin/shop-products/check/trust-info || return 1
  pc 4 "the admin service does not serve its page" wait_code 200 http://127.0.0.1:8081/ || return 1
  pc 5 "the admin service does not serve admin.js" wait_code 200 http://127.0.0.1:8081/admin.js || return 1
  pc 6 "the admin service is not listening on 127.0.0.1:8081 only" admin_loopback_only || return 1
  pc 7 "public /api/health did not answer 200" wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health || return 1
  pc 8 "public /api/health JSON was not ok" health_json_ok || return 1
  pc 9 "public site exposed /admin (expected 404)" wait_code 404 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/admin || return 1
  pc 10 "public site exposed the trust-info route (expected 404)" wait_code 404 -X PATCH -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8080/api/admin/shop-products/check/trust-info || return 1
  pc 11 "the public service is not active" systemctl is-active --quiet "$PUBLIC_UNIT" || return 1
  pc 12 "the tunnel is not active, or did not stay active for three checks" tunnel_steady || return 1
  pc 13 "the public service did not restart onto the new code" not_same_pid "$PUBLIC_UNIT" "$public_pid_before" || return 1
  pc 14 "the single-product or related-products answer still names a shop, or the product list lost its shop fields" product_answers_name_no_shop || return 1
  pc 15 "the public product list did not answer, or carries a blank identifier, a private field or the seller flag" public_json_is_clean || return 1
  pc 16 "the Merchant feed is incomplete or carries an empty barcode or model number" feed_is_complete || return 1
  pc 17 "a private file or the download guard changed" private_files_stay_private || return 1
  pc 18 "the shop page or one of its files is not served as released" storefront_checks || return 1
  pc 19 "the seller route is not switched off" seller_route_is_off || return 1
  pc 20 "the Deals offers still carry a shop name, or did not answer" recommendations_name_no_shop || return 1
  pc 21 "the dealer settings route did not answer 401 without a session" wait_code 401 http://127.0.0.1:8081/api/admin/authorised-dealers || return 1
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
    printf 'SELLER_AUTO_ROLLBACK=START snapshot=%s\n' "$snapshot" >&2
    if [ "$admin_stopped" -eq 0 ] && ! admin_stop; then
      printf 'SELLER_AUTO_ROLLBACK=INCOMPLETE reason=admin_isolation_failed snapshot=%s\n' "$snapshot" >&2
    elif ! restore_snapshot "$snapshot"; then
      printf 'SELLER_AUTO_ROLLBACK=INCOMPLETE reason=snapshot_restore_failed snapshot=%s\n' "$snapshot" >&2
    elif ! admin_start; then
      printf 'SELLER_AUTO_ROLLBACK=INCOMPLETE reason=restored_admin_failed snapshot=%s\n' "$snapshot" >&2
    elif [ "$public_restarted" -eq 1 ] && ! public_restart; then
      printf 'SELLER_AUTO_ROLLBACK=INCOMPLETE reason=restored_public_failed snapshot=%s\n' "$snapshot" >&2
    elif ! verify_restored_snapshot "$snapshot"; then
      printf 'SELLER_AUTO_ROLLBACK=INCOMPLETE reason=restored_integrity_or_health_failed snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$protected_baseline" ] || ! data_unharmed "$protected_baseline" >&2; then
      printf 'SELLER_AUTO_ROLLBACK=INCOMPLETE reason=protected_data_records_missing_or_baseline_unavailable snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$config_baseline" ] || [ "$config_baseline" != "$(config_digest)" ]; then
      printf 'SELLER_AUTO_ROLLBACK=INCOMPLETE reason=backup_configuration_changed snapshot=%s\n' "$snapshot" >&2
    else
      rollback_status=0
      printf 'SELLER_AUTO_ROLLBACK=PASS snapshot=%s database_restored=no\n' "$snapshot" >&2
    fi
    [ "$rollback_status" -eq 0 ] || printf 'SELLER_AUTO_ROLLBACK=MANUAL_RECOVERY_REQUIRED tunnel_follows_the_public_service=yes public_restarted_onto_new_code=%s\n' "$public_restarted" >&2
  elif [ "$status" -ne 0 ] && [ "$admin_stopped" -eq 1 ]; then
    admin_start || printf 'SELLER_ADMIN_RESTART_FAILED: start %s manually after review\n' "$ADMIN_UNIT" >&2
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
  expect_file "$here/SELLER_PREFLIGHT_READONLY.sh" || die "reviewed preflight script is missing"
  tmp="$(mktemp -d /var/tmp/v4y-seller-deploy.XXXXXXXX)"
  chmod 700 "$tmp"
  # Copy first, verify the COPIES, and only ever use the copies (no check-then-use window).
  install -m 0600 -- "$payload" "$tmp/payload.zip"
  install -m 0700 -- "$here/SELLER_PREFLIGHT_READONLY.sh" "$tmp/preflight.sh"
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
  migration_check "$tmp" "$BACKUP_ROOT/$backup_stamp/styledash.db" || die "the new shop code failed on a copy of the backup; nothing was changed"
  pass "the new code worked on a copy of backup $backup_stamp: no shop field in a product answer, list unchanged, no row changed"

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
  printf 'SELLER_DEPLOYMENT=PASS payload_sha256=%s new_manifest_sha256=%s backup_stamp=%s rollback_snapshot=%s records_lost=no database_changed=no orders_changed=no product_values_changed=no\n' \
    "$EXPECTED_PAYLOAD_SHA256" "$new_manifest_sha256" "$backup_stamp" "$snapshot"
}

run_rollback() {
  local rb="$1" before config_before relative answer
  [ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"
  require_trusted_location || return 1
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-seller-*) ;; *) die "rollback snapshot path is not one this release made" ;; esac
  rb="$(readlink -f -- "$rb")"
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-seller-*) ;; *) die "resolved rollback path escaped the snapshot root" ;; esac
  [ -d "$rb" ] && [ ! -L "$rb" ] || die "rollback snapshot is unavailable or symlinked"
  (cd "$rb" && sha256sum --quiet -c SNAPSHOT.sha256) || die "rollback snapshot integrity failed"
  for relative in "${REPLACED[@]}"; do
    [ "$(sha "$rb/$relative")" = "${OLD[$relative]}" ] || die "rollback copy of $relative is not the pinned baseline"
    [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || die "current $relative is not the file this release installed"
  done
  pin_old_manifest "$rb/.migration/artifact-files-remediated.sha256" || die "rollback manifest is not a pinned baseline"
  live_manifest_is_this_release || die "the live manifest is not the one this deploy left behind (is a later release live?); nothing was changed"
  require_terminal
  IFS= read -r -p 'Type ROLLBACK SELLER RELEASE to continue: ' answer </dev/tty
  [ "$answer" = 'ROLLBACK SELLER RELEASE' ] || die "operator confirmation did not match"
  acquire_locks
  live_manifest_is_this_release || die "a later release or a change appeared; nothing was changed"
  for relative in "${!NEW[@]}"; do [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || die "$relative differs from this release; rollback refused"; done
  tmp="$(mktemp -d /var/tmp/v4y-seller-rollback.XXXXXXXX)"; chmod 700 "$tmp"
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
  printf 'SELLER_ROLLBACK=PASS snapshot=%s database_restored=no database_written=no\n' "$rb"
}

[ "$#" -eq 2 ] || { printf 'usage: sudo %s --deploy /absolute/payload.zip | --rollback /absolute/snapshot\n' "$0" >&2; exit 2; }
case "$1" in
  --deploy) run_deploy "$2" ;;
  --rollback) run_rollback "$2" ;;
  *) die "unknown operation: $1" ;;
esac
