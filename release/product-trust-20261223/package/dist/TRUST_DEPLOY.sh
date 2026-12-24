#!/usr/bin/env bash
# Vibe4You buyer trust on product pages (V4Y-TRUST-20261223): guarded deploy and rollback.
# Derived by exact-match edits from the 22 December TRUST release script. Installs on top of that release.
# Replaces 9 files with their manifest rows: public serve.py, styledash_shops.py, styledash_reviews.py and index.html;
# admin serve.py, styledash_shops.py, styledash_reviews.py, admin.js and the admin page. ADDS 56 renamed shop page files
# (server/assets/*-v4y-trust-r1.*; the old ones stay, so an open browser tab keeps working).
# BOTH services restart: public first, then admin. The tunnel restarts with the public service and is also started explicitly
# afterwards, so a rollback after a crashed public service cannot leave the tunnel down.
# Starting the new code adds two NEW tables (authorised_dealer_settings, product_trust_info) and records schema markers 14 and
# 15. The change is first tried on a COPY of the fresh backup with the new code of both services. No order, invoice, price,
# product or review row is edited by the deploy. A rollback restores code only: the two empty tables stay (old code ignores them).
# Never reads or writes any payment credential or setting, never touches the backup script/units/timer.
# Run only with the owner's exact "RELEASE APPROVED <payload sha256>" phrase typed by the owner at the prompt.
set -Eeuo pipefail
umask 077
export PATH="/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export LC_ALL=C
unset PYTHONPATH PYTHONHOME PYTHONSTARTUP PYTHONUSERBASE PYTHONINSPECT PYTHONWARNINGS

readonly EXPECTED_PAYLOAD_SHA256="174c7a7151e2fdf9a9299909bee49db37dc8384cd10a1d6e8ad363582d345fba"
readonly EXPECTED_PREFLIGHT_SHA256="2bea4bf6af471436cf4d8d2232d7366f847f991f0b0bcec89a65d2279872ba98"
readonly EXPECTED_NEW_MANIFEST="0530dc19336f2f806fd0cea30e17f436d5c9e215f2bc573a6a7a0242cc54c696"
readonly APP_ROOT="/opt/vibe4you-production"
readonly DATA_ROOT="/var/lib/vibe4you-production"
readonly BACKUP_ROOT="/var/backups/vibe4you-production/data"
readonly SNAPSHOT_ROOT="/var/backups/vibe4you-production/release-snapshots"
readonly MANIFEST="$APP_ROOT/.migration/artifact-files-remediated.sha256"
readonly LOCK_DIR="/run/v4y-trust.lock"
readonly SELF_HEAL_LOCK="/tmp/vibe4you-self-heal.lock"
readonly ADMIN_UNIT="vibe4you-production-admin.service"
readonly PUBLIC_UNIT="vibe4you-production-public.service"
readonly TUNNEL_UNIT="vibe4you-cloudflared.service"
# The one live manifest this release may be installed on.
readonly KNOWN_MANIFESTS=("226a555f0cf70dcde535e208b3aff32e8b773d8c92d225578ef3bdbd41666bef")
OLD_MANIFEST_SHA256=""
readonly REPLACED=(admin/serve.py admin/styledash_shops.py admin/styledash_reviews.py admin/admin/admin.js admin/admin/index.html server/serve.py server/styledash_shops.py server/styledash_reviews.py server/index.html)
readonly ADDED=(server/assets/AuthPage-DdPolTCV-v4y-trust-r1.js server/assets/CartDrawer-C-5Jk24c-v4y-trust-r1.js server/assets/Categories-D3F5K7Iz-v4y-trust-r1.js server/assets/Checkout-DmmfmeKk-v4y-trust-r1.js server/assets/Help-CoUxhEzf-v4y-trust-r1.js server/assets/Home-MLk-Vyxe-v4y-trust-r1.js server/assets/NotFound-CJDcyxdR-v4y-trust-r1.js server/assets/Offers-BRa1Xh-o-v4y-trust-r1.js server/assets/OrderSuccess-DuVYT0jB-v4y-trust-r1.js server/assets/OrderTracking-D7tSHMZQ-v4y-trust-r1.js server/assets/Orders-Cn6lwD6k-v4y-trust-r1.js server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-trust-r1.js server/assets/PasswordRecovery-XOXlX37H-v4y-trust-r1.js server/assets/PaymentTestProduct-CrM0dV54-v4y-trust-r1.js server/assets/Privacy-BhC6qJ0h-v4y-trust-r1.js server/assets/ProductCard-qnCHrzMh-v4y-trust-r1.js server/assets/ProductDetail-CvQ_LhJ--v4y-trust-r1.js server/assets/ProductPagination-D112Lo5A-v4y-trust-r1.js server/assets/Products-DSTsw2bW-v4y-trust-r1.js server/assets/Profile-B5Zhrhx3-v4y-trust-r1.js server/assets/Returns-B0TWXGCR-v4y-trust-r1.js server/assets/SEO-DZgr-RBr-v4y-trust-r1.js server/assets/StoreDetail-b161Q6hN-v4y-trust-r1.js server/assets/StoreImage-DwkkglaO-v4y-trust-r1.js server/assets/Stores-DEM_OnT8-v4y-trust-r1.js server/assets/Terms-B1E-Y1qk-v4y-trust-r1.js server/assets/VendorOnboarding-BsmUPytx-v4y-trust-r1.js server/assets/Wishlist-DoTTiRsZ-v4y-trust-r1.js server/assets/arrow-right-DhLnpMvV-v4y-trust-r1.js server/assets/categories-C-uMYXyt-v4y-trust-r1.js server/assets/chevron-left-Ce9od1i3-v4y-trust-r1.js server/assets/chevron-right-BBZulVyo-v4y-trust-r1.js server/assets/circle-check-94cP9Asr-v4y-trust-r1.js server/assets/circle-check-big-YxfPTOvn-v4y-trust-r1.js server/assets/circle-x-D-PISaFi-v4y-trust-r1.js server/assets/clock-3-DqLyMaZJ-v4y-trust-r1.js server/assets/delivery-request-view-v4y-trust-r1.css server/assets/delivery-request-view-v4y-trust-r1.js server/assets/deliveryRequestApi-CZpm9t97-v4y-trust-r1.js server/assets/firebaseClient-B8Q2FPL--v4y-trust-r1.js server/assets/index-MMTPd8z_-v4y-trust-r1.js server/assets/map-pin-l8Oy_Rp3-v4y-trust-r1.js server/assets/navigation-CO5d9oN5-v4y-trust-r1.js server/assets/package-BUraWBKW-v4y-trust-r1.js server/assets/paymentApi-P94e14Sf-v4y-trust-r1.js server/assets/plus-Br5X9t6--v4y-trust-r1.js server/assets/product-stories-bc220500-v4y-trust-r1.js server/assets/products-DDTJzgQ3-v4y-trust-r1.js server/assets/rotate-ccw-DQL9F9zB-v4y-trust-r1.js server/assets/save-Bzq3yNjr-v4y-trust-r1.js server/assets/star-DRsAYDnG-v4y-trust-r1.js server/assets/tag-DASHTBgF-v4y-trust-r1.js server/assets/trash-2-Bcyafx5t-v4y-trust-r1.js server/assets/triangle-alert-CyYC8VH9-v4y-trust-r1.js server/assets/truck-CCwIHnPl-v4y-trust-r1.js server/assets/useProductPagination-DQRotuP9-v4y-trust-r1.js)
declare -A OLD=(
  [admin/serve.py]="f85c9ee0fb28ad5c19af700e82265910250ed5a08ea1d5f953f6ac2007a0d7ca"
  [admin/styledash_shops.py]="f3c8379a8844a65da5201ebe7d1cd9cdc722e5f9bd19f4d4aca59a713bed1a35"
  [admin/styledash_reviews.py]="fb654e67ee030de9213f23ca789b7e8f5b7a2a970d393e2529f848de8946a007"
  [admin/admin/admin.js]="4a477dc1cd40186713f9252bfc2778d323ad34bd735d7d241029a5a6fd688aef"
  [admin/admin/index.html]="469b7772f463e1cca6d352db06a9a43e9c35203d13311e61ae905f6ea8bfc42a"
  [server/serve.py]="5e87de830233b635a1f1a907ffca444fbad2769ed8e52b111069a488eafe277f"
  [server/styledash_shops.py]="9456a67c67f1b8646bb055de207f4bd94922db26af334b952c0b41bd51f93bff"
  [server/styledash_reviews.py]="fb654e67ee030de9213f23ca789b7e8f5b7a2a970d393e2529f848de8946a007"
  [server/index.html]="869d03c3a255f442f89f50685c6da6ce99ecfdaeb8c99db6b372b3677d2089a5"
)
declare -A NEW=(
  [server/serve.py]="b057567ae85497b58d9a3b943f79aa1f63a7ede9342e0a4242c03c71da3348e9"
  [server/styledash_shops.py]="73b8a98b5f63b88916206dac40b90a5b5b1c86d3b5df5696a1549f208f4b3010"
  [server/styledash_reviews.py]="0484fc9caf1bade4b1e02d06b316a82e4313e721abae0b79aa1fc10c344b2a50"
  [admin/serve.py]="3c28fb84b1a283390c417681f46273b7c28bed116f29ce832160e1d000a2328b"
  [admin/styledash_shops.py]="f1548793c2aa5c075a8662f4a5e1fea8707e6d7ca59495679abda491b8ec9262"
  [admin/styledash_reviews.py]="0484fc9caf1bade4b1e02d06b316a82e4313e721abae0b79aa1fc10c344b2a50"
  [admin/admin/admin.js]="d526c02505487aaa593e9412a08736877315e59f24ff61d0f07e8a2923b8118f"
  [admin/admin/index.html]="7db2dd65f643aaada6b957b19bd06202a68ac20d18a4320e199560fc5e036a84"
  [server/assets/AuthPage-DdPolTCV-v4y-trust-r1.js]="68741bc46a87a41323362febda5660b8ded0070b0b1f55f3a1aa0bfffcafe5fc"
  [server/assets/CartDrawer-C-5Jk24c-v4y-trust-r1.js]="05a279aef9070adbab6ca135f9186467b28e55600dc5f8d83707a6d1f86c0917"
  [server/assets/Categories-D3F5K7Iz-v4y-trust-r1.js]="6c94a0bcf855bfacab3f7be1c4342eb137f65315aa63dac48dceb36f56f5e612"
  [server/assets/Checkout-DmmfmeKk-v4y-trust-r1.js]="e70a62e50fbbca0ed9daf00fab626688678c2f922af46a2f288c6ec768c5f8d7"
  [server/assets/Help-CoUxhEzf-v4y-trust-r1.js]="9a9de837532488b404c7b53a11e0882c9d5cfe962e42755c3b88b7dbfe7962e8"
  [server/assets/Home-MLk-Vyxe-v4y-trust-r1.js]="4258252daeabfde7f335aac5eb7d5fbaa1a65bf9dfefcc4b5b937044b2368f35"
  [server/assets/NotFound-CJDcyxdR-v4y-trust-r1.js]="082c55af5210b854fba4bc8cbf36be53c41dea5cc5ab0dc5ab761c75092ae0da"
  [server/assets/Offers-BRa1Xh-o-v4y-trust-r1.js]="d7d87df03768521fcfc78f62deb5696aee9eb6de6c005669a80420ee52182f08"
  [server/assets/OrderSuccess-DuVYT0jB-v4y-trust-r1.js]="294e2e3eda7425d3a5869e5602672859dfbb1d693be3c41b824a2722dfbddb8f"
  [server/assets/OrderTracking-D7tSHMZQ-v4y-trust-r1.js]="3a0f82f6d304675a315848345fb88422b7c2d4902c8bc082c6f02babb6fe7c23"
  [server/assets/Orders-Cn6lwD6k-v4y-trust-r1.js]="1b1488f50a17cc5d61d2d972c7fb50fbec1dcd0553172aff9eb4d5a4fbb0be2b"
  [server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-trust-r1.js]="5a16c4e8d749c67ebf86477fbef77e7a91d55d5830b7444cbba5b7fc18dd3ff5"
  [server/assets/PasswordRecovery-XOXlX37H-v4y-trust-r1.js]="d073ed253d1cb936633106dac7998256376cea9a2d71cc8a252efcc0dba4d312"
  [server/assets/PaymentTestProduct-CrM0dV54-v4y-trust-r1.js]="6fd134e7e3d1dcb3986193ec368f7af3c0b19f94679ffef5680510d9203c2500"
  [server/assets/Privacy-BhC6qJ0h-v4y-trust-r1.js]="d91ced4a3ee685f7d0978a75e68f63ea32c3fc1b2c009e8646d559b6e63d31af"
  [server/assets/ProductCard-qnCHrzMh-v4y-trust-r1.js]="349d3f3facbaa488b7c35f9e4075326e113f2be6f89ab654e3eac4f5c9f18a7b"
  [server/assets/ProductDetail-CvQ_LhJ--v4y-trust-r1.js]="a004e86c4e5b27403c4ac7543bc40733e8f994a38792e4866babd30ab96e533b"
  [server/assets/ProductPagination-D112Lo5A-v4y-trust-r1.js]="02388ee1b3c3a5d5d747f7ff06bd009be3597f232e3e797829759020d592fa33"
  [server/assets/Products-DSTsw2bW-v4y-trust-r1.js]="61a1cf62c03f1addfba1d297b4e3f2548f9ba10ee971024648730c6e10920fbe"
  [server/assets/Profile-B5Zhrhx3-v4y-trust-r1.js]="724ba764e06a9a30420610db5b6c6b21be178dd25d157e6c7a16e1053d4c91ab"
  [server/assets/Returns-B0TWXGCR-v4y-trust-r1.js]="4f99d7c3438956f023189741fccd491e799be61aa33ee6c18002801fe92cf754"
  [server/assets/SEO-DZgr-RBr-v4y-trust-r1.js]="95b824512477018a8d0abc4f89b79e1238b559d926b4a90622e76704f1715f75"
  [server/assets/StoreDetail-b161Q6hN-v4y-trust-r1.js]="aae72edc9e3dc6a2b6c80861387a4e3e6156e6b4c1512d6b253f531a9a5f5228"
  [server/assets/StoreImage-DwkkglaO-v4y-trust-r1.js]="a93606042d77f297693a0fe74ab4873b4ddc398383be789127a93cfa82eaa4be"
  [server/assets/Stores-DEM_OnT8-v4y-trust-r1.js]="165e1666e27d3207074db266651839648a26a72ca5769e24b6a12c1e2b0f24f3"
  [server/assets/Terms-B1E-Y1qk-v4y-trust-r1.js]="a49b85fd66ca1cde8b75a44bdb94a24467f0059b26b7955056a707e9c04e1ec6"
  [server/assets/VendorOnboarding-BsmUPytx-v4y-trust-r1.js]="1862e544dc0933c8be7c80604920204169269b561ff9a193085a3028b5100d5a"
  [server/assets/Wishlist-DoTTiRsZ-v4y-trust-r1.js]="524e7e54493d990d21f908907d8d6043aae9ad90d4dccc6b47c5d6f466243b57"
  [server/assets/arrow-right-DhLnpMvV-v4y-trust-r1.js]="f4858e13e1ee1ae678605886d35ad3c09ac9feef4d940a90bc98d222dbfccfec"
  [server/assets/categories-C-uMYXyt-v4y-trust-r1.js]="1f4119c9be577af065e0f936d074c28e6aed7be3914552ccc7e90259f2fc9174"
  [server/assets/chevron-left-Ce9od1i3-v4y-trust-r1.js]="0325c72549d2fc6994f606d31f2066f8597abd2e91bc3c2d7797ffe353230ebe"
  [server/assets/chevron-right-BBZulVyo-v4y-trust-r1.js]="26baa853451777d05d8a23636438f7c4029f9695c4c7ec0ce8466349dfdbdcd2"
  [server/assets/circle-check-94cP9Asr-v4y-trust-r1.js]="c0336f97eae939beca97b855d00da0d6e104d612309dc92c5884051a0144b646"
  [server/assets/circle-check-big-YxfPTOvn-v4y-trust-r1.js]="c66806773c30779a731c6c668fd21066d3144e81b3003d30f67b9ec5f94808db"
  [server/assets/circle-x-D-PISaFi-v4y-trust-r1.js]="1c6fd159362b25adbef15168a7e5472f17ad147cae4a58e141d105f2eb5829c5"
  [server/assets/clock-3-DqLyMaZJ-v4y-trust-r1.js]="ad3a680d9658a98f5dfaaa6de56a649d38614438feba00f415cc33d27eca4021"
  [server/assets/delivery-request-view-v4y-trust-r1.css]="56694adb646a21e0d26befab3d441748111a431c5f2354ba027427ed2e8ca55a"
  [server/assets/delivery-request-view-v4y-trust-r1.js]="40610735bafdb307e8b92dd1a1180a6fc669c4f509d7a6e6d600a35023780924"
  [server/assets/deliveryRequestApi-CZpm9t97-v4y-trust-r1.js]="d04b7de0722564a99f6b733d170ccc5754da41219ca6c4df311fb70d9d070209"
  [server/assets/firebaseClient-B8Q2FPL--v4y-trust-r1.js]="e9912cda8c8aa7631961f380f2adb4f5aadd99a3a0d8112ee9f0563aef4793ed"
  [server/assets/index-MMTPd8z_-v4y-trust-r1.js]="a092bacdd906366119909ec9f2b47908894c181943030a849d8f298954567c19"
  [server/assets/map-pin-l8Oy_Rp3-v4y-trust-r1.js]="92b93c613b95a1a10a5532faee3514e5a61060385f17233ebb029ecf52c55ff7"
  [server/assets/navigation-CO5d9oN5-v4y-trust-r1.js]="26d676ee3edd2ad2347f37b39f737908e4a94afb9795503eb644a100275d8a3d"
  [server/assets/package-BUraWBKW-v4y-trust-r1.js]="cb5b59d0761e7434426aa1201b6c724590cc109f0f805387a0f2d67d05ae594c"
  [server/assets/paymentApi-P94e14Sf-v4y-trust-r1.js]="5a490c6bb81bca683906a1e6e673ff07689077032e97ee73fe4f88d9936895aa"
  [server/assets/plus-Br5X9t6--v4y-trust-r1.js]="3ab7a0026ee6280ebe56bc911f2b53fc4603b16b86b9464c84ce7f946dce120d"
  [server/assets/product-stories-bc220500-v4y-trust-r1.js]="2728823bf747fe0b142c6049e5d2021efa545488cb8d74030d3b3677e5daf087"
  [server/assets/products-DDTJzgQ3-v4y-trust-r1.js]="3dde1684d963cb3c59d3d2f4cc8e7ee8f5624e1db56eaa69d708add47aca5bac"
  [server/assets/rotate-ccw-DQL9F9zB-v4y-trust-r1.js]="17a2f17e9a66d8517ac54a0e72a1283de2e0ba989d45dcafcd32b152773da75f"
  [server/assets/save-Bzq3yNjr-v4y-trust-r1.js]="d03a5f62c410b110ab10c0e250ee572e1d738dc9c594d4e7acf91b7173a9c559"
  [server/assets/star-DRsAYDnG-v4y-trust-r1.js]="8e6c4b68be20f5bcc898e365a6b4511d805c581eb5d9d476578d333db6fcd063"
  [server/assets/tag-DASHTBgF-v4y-trust-r1.js]="ae18963823b3521cab3554ebb899af857bf504eb1fd1dfb3bb522c64ec69ec9f"
  [server/assets/trash-2-Bcyafx5t-v4y-trust-r1.js]="76e599c2582afc89c547c31d2c2c768d95bd8f325ee52d05b00602738b37f090"
  [server/assets/triangle-alert-CyYC8VH9-v4y-trust-r1.js]="98c0c0ead42317b3445be30634e7500b9ff6abd38ac507e3e49ad68e9c46c122"
  [server/assets/truck-CCwIHnPl-v4y-trust-r1.js]="69852c03a2a57540c0216eacb82d85765571a39a27a22f48636c4b0d499e64ce"
  [server/assets/useProductPagination-DQRotuP9-v4y-trust-r1.js]="40225484ab362d61f5712b0c9e3f1b3b875f42edada4f04ad96fe1a7b5d1ee87"
  [server/index.html]="23ac4b4b421f3b82835c6bde7386f98267aeaecf23a637ba780e55180fc6f382"
)
declare -A UNCHANGED=(
  [admin/styledash_security.py]="fd2d62e042dbb1605f30ab8adce2fe989336ef25c93d50242ebe88a82d455509"
  [admin/catalog_normalization.py]="e913bbcfed3fb730401d4394496a54f5b05bf30f1e7d0d933ceb4534d5b7d10b"
  [admin/store_categories.py]="1475a2a1c721d9801355dd5a610d8c6b26f47cd2685c75c665de55ef9ac9c66c"
  [admin/styledash_admin.py]="6976c7e4bd101f4f134d603a05cf3ee2411e668362749f6d376de6ab5cb959bf"
  [server/styledash_security.py]="d4f49c7a5f34849a5105fd6f247c77ec13fb16a9e196fa29e354e92110e55ae4"
  [server/catalog_normalization.py]="de318ae192e0d2c799a4c38695349818734fd69043f8d98f2289bf063744eeb3"
  [server/store_categories.py]="2e2a7ba757d1e2b5ea301e8c9295928beea05326ff3a6bad38411d00c38219c4"
  [server/seo_catalog.py]="bce8875d48126c266bfc7668f13ac15609f236836591016b1afbfda0d62cc47f"
  [server/watch_seo_titles.json]="2164ffb517ab4a0d4f68918d8ed95d3f5d3873d3cdeb02c84c8ba06d7049a761"
  [server/watch_merchant_fields.py]="471389f1edf41eb9ec48c687d41a9feb00269e32bd4dbe1a38ccbb582f41b4c8"
  [server/watch_seo_titles.py]="0aa87f53880ac5a5a4f92b8232f72b342327cd6060e781ffc22383513b92c187"
  [server/merchant_field_edits.json]="2b5b95f808d341674995d7f8cf85e465b93c8ed3d370613f3ca7a928b96caef1"
  [server/product_stories.py]="3b06a9cc2c862f0aa0ee3dbed6f90166e7a212e3bbbb39aeddf69ecabd1b210f"
  [admin/product_stories.py]="3b06a9cc2c862f0aa0ee3dbed6f90166e7a212e3bbbb39aeddf69ecabd1b210f"
  [server/assets/v4y-stories-universal-20261223-r2.js]="cd2cd5e43f645c9f27167495076f67b92d04d94e5e5b56a86783a74bd9e8d341"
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

die() { printf 'TRUST_DEPLOY_FAIL: %s\n' "$*" >&2; return 1; }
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
  printf 'TRUST_ISOLATION_FAIL unit=%s active_state=%s\n' "$unit" "$state" >&2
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
# TRUST r2: the tunnel unit follows the public service, but starting a STOPPED or FAILED public service does NOT start the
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
Prints one TRUST_DATA_CHECK=... line (counts and table names only, never record contents or keys).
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
        print("TRUST_DATA_CHECK=FAIL " + "; ".join(problems))
        return False
    print(f"TRUST_DATA_CHECK=OK records_checked={checked} records_lost=0 records_added={added} content_edited_in={','.join(edited) or 'nothing'}")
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
    "admin/styledash_shops.py",
    "admin/styledash_reviews.py",
    "admin/admin/admin.js",
    "admin/admin/index.html",
    "server/serve.py",
    "server/styledash_shops.py",
    "server/styledash_reviews.py",
    "server/index.html",
    "server/assets/AuthPage-DdPolTCV-v4y-trust-r1.js",
    "server/assets/CartDrawer-C-5Jk24c-v4y-trust-r1.js",
    "server/assets/Categories-D3F5K7Iz-v4y-trust-r1.js",
    "server/assets/Checkout-DmmfmeKk-v4y-trust-r1.js",
    "server/assets/Help-CoUxhEzf-v4y-trust-r1.js",
    "server/assets/Home-MLk-Vyxe-v4y-trust-r1.js",
    "server/assets/NotFound-CJDcyxdR-v4y-trust-r1.js",
    "server/assets/Offers-BRa1Xh-o-v4y-trust-r1.js",
    "server/assets/OrderSuccess-DuVYT0jB-v4y-trust-r1.js",
    "server/assets/OrderTracking-D7tSHMZQ-v4y-trust-r1.js",
    "server/assets/Orders-Cn6lwD6k-v4y-trust-r1.js",
    "server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-trust-r1.js",
    "server/assets/PasswordRecovery-XOXlX37H-v4y-trust-r1.js",
    "server/assets/PaymentTestProduct-CrM0dV54-v4y-trust-r1.js",
    "server/assets/Privacy-BhC6qJ0h-v4y-trust-r1.js",
    "server/assets/ProductCard-qnCHrzMh-v4y-trust-r1.js",
    "server/assets/ProductDetail-CvQ_LhJ--v4y-trust-r1.js",
    "server/assets/ProductPagination-D112Lo5A-v4y-trust-r1.js",
    "server/assets/Products-DSTsw2bW-v4y-trust-r1.js",
    "server/assets/Profile-B5Zhrhx3-v4y-trust-r1.js",
    "server/assets/Returns-B0TWXGCR-v4y-trust-r1.js",
    "server/assets/SEO-DZgr-RBr-v4y-trust-r1.js",
    "server/assets/StoreDetail-b161Q6hN-v4y-trust-r1.js",
    "server/assets/StoreImage-DwkkglaO-v4y-trust-r1.js",
    "server/assets/Stores-DEM_OnT8-v4y-trust-r1.js",
    "server/assets/Terms-B1E-Y1qk-v4y-trust-r1.js",
    "server/assets/VendorOnboarding-BsmUPytx-v4y-trust-r1.js",
    "server/assets/Wishlist-DoTTiRsZ-v4y-trust-r1.js",
    "server/assets/arrow-right-DhLnpMvV-v4y-trust-r1.js",
    "server/assets/categories-C-uMYXyt-v4y-trust-r1.js",
    "server/assets/chevron-left-Ce9od1i3-v4y-trust-r1.js",
    "server/assets/chevron-right-BBZulVyo-v4y-trust-r1.js",
    "server/assets/circle-check-94cP9Asr-v4y-trust-r1.js",
    "server/assets/circle-check-big-YxfPTOvn-v4y-trust-r1.js",
    "server/assets/circle-x-D-PISaFi-v4y-trust-r1.js",
    "server/assets/clock-3-DqLyMaZJ-v4y-trust-r1.js",
    "server/assets/delivery-request-view-v4y-trust-r1.css",
    "server/assets/delivery-request-view-v4y-trust-r1.js",
    "server/assets/deliveryRequestApi-CZpm9t97-v4y-trust-r1.js",
    "server/assets/firebaseClient-B8Q2FPL--v4y-trust-r1.js",
    "server/assets/index-MMTPd8z_-v4y-trust-r1.js",
    "server/assets/map-pin-l8Oy_Rp3-v4y-trust-r1.js",
    "server/assets/navigation-CO5d9oN5-v4y-trust-r1.js",
    "server/assets/package-BUraWBKW-v4y-trust-r1.js",
    "server/assets/paymentApi-P94e14Sf-v4y-trust-r1.js",
    "server/assets/plus-Br5X9t6--v4y-trust-r1.js",
    "server/assets/product-stories-bc220500-v4y-trust-r1.js",
    "server/assets/products-DDTJzgQ3-v4y-trust-r1.js",
    "server/assets/rotate-ccw-DQL9F9zB-v4y-trust-r1.js",
    "server/assets/save-Bzq3yNjr-v4y-trust-r1.js",
    "server/assets/star-DRsAYDnG-v4y-trust-r1.js",
    "server/assets/tag-DASHTBgF-v4y-trust-r1.js",
    "server/assets/trash-2-Bcyafx5t-v4y-trust-r1.js",
    "server/assets/triangle-alert-CyYC8VH9-v4y-trust-r1.js",
    "server/assets/truck-CCwIHnPl-v4y-trust-r1.js",
    "server/assets/useProductPagination-DQRotuP9-v4y-trust-r1.js"}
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
  snapshot="$SNAPSHOT_ROOT/v4y-trust-$stamp"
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
replaced = {"admin/serve.py": "f85c9ee0fb28ad5c19af700e82265910250ed5a08ea1d5f953f6ac2007a0d7ca", "admin/styledash_shops.py": "f3c8379a8844a65da5201ebe7d1cd9cdc722e5f9bd19f4d4aca59a713bed1a35", "admin/styledash_reviews.py": "fb654e67ee030de9213f23ca789b7e8f5b7a2a970d393e2529f848de8946a007", "admin/admin/admin.js": "4a477dc1cd40186713f9252bfc2778d323ad34bd735d7d241029a5a6fd688aef", "admin/admin/index.html": "469b7772f463e1cca6d352db06a9a43e9c35203d13311e61ae905f6ea8bfc42a", "server/serve.py": "5e87de830233b635a1f1a907ffca444fbad2769ed8e52b111069a488eafe277f", "server/styledash_shops.py": "9456a67c67f1b8646bb055de207f4bd94922db26af334b952c0b41bd51f93bff", "server/styledash_reviews.py": "fb654e67ee030de9213f23ca789b7e8f5b7a2a970d393e2529f848de8946a007", "server/index.html": "869d03c3a255f442f89f50685c6da6ce99ecfdaeb8c99db6b372b3677d2089a5"}
added = ["server/assets/AuthPage-DdPolTCV-v4y-trust-r1.js", "server/assets/CartDrawer-C-5Jk24c-v4y-trust-r1.js", "server/assets/Categories-D3F5K7Iz-v4y-trust-r1.js", "server/assets/Checkout-DmmfmeKk-v4y-trust-r1.js", "server/assets/Help-CoUxhEzf-v4y-trust-r1.js", "server/assets/Home-MLk-Vyxe-v4y-trust-r1.js", "server/assets/NotFound-CJDcyxdR-v4y-trust-r1.js", "server/assets/Offers-BRa1Xh-o-v4y-trust-r1.js", "server/assets/OrderSuccess-DuVYT0jB-v4y-trust-r1.js", "server/assets/OrderTracking-D7tSHMZQ-v4y-trust-r1.js", "server/assets/Orders-Cn6lwD6k-v4y-trust-r1.js", "server/assets/OutsideDeliveryRequests-ClStqVLS-v4y-trust-r1.js", "server/assets/PasswordRecovery-XOXlX37H-v4y-trust-r1.js", "server/assets/PaymentTestProduct-CrM0dV54-v4y-trust-r1.js", "server/assets/Privacy-BhC6qJ0h-v4y-trust-r1.js", "server/assets/ProductCard-qnCHrzMh-v4y-trust-r1.js", "server/assets/ProductDetail-CvQ_LhJ--v4y-trust-r1.js", "server/assets/ProductPagination-D112Lo5A-v4y-trust-r1.js", "server/assets/Products-DSTsw2bW-v4y-trust-r1.js", "server/assets/Profile-B5Zhrhx3-v4y-trust-r1.js", "server/assets/Returns-B0TWXGCR-v4y-trust-r1.js", "server/assets/SEO-DZgr-RBr-v4y-trust-r1.js", "server/assets/StoreDetail-b161Q6hN-v4y-trust-r1.js", "server/assets/StoreImage-DwkkglaO-v4y-trust-r1.js", "server/assets/Stores-DEM_OnT8-v4y-trust-r1.js", "server/assets/Terms-B1E-Y1qk-v4y-trust-r1.js", "server/assets/VendorOnboarding-BsmUPytx-v4y-trust-r1.js", "server/assets/Wishlist-DoTTiRsZ-v4y-trust-r1.js", "server/assets/arrow-right-DhLnpMvV-v4y-trust-r1.js", "server/assets/categories-C-uMYXyt-v4y-trust-r1.js", "server/assets/chevron-left-Ce9od1i3-v4y-trust-r1.js", "server/assets/chevron-right-BBZulVyo-v4y-trust-r1.js", "server/assets/circle-check-94cP9Asr-v4y-trust-r1.js", "server/assets/circle-check-big-YxfPTOvn-v4y-trust-r1.js", "server/assets/circle-x-D-PISaFi-v4y-trust-r1.js", "server/assets/clock-3-DqLyMaZJ-v4y-trust-r1.js", "server/assets/delivery-request-view-v4y-trust-r1.css", "server/assets/delivery-request-view-v4y-trust-r1.js", "server/assets/deliveryRequestApi-CZpm9t97-v4y-trust-r1.js", "server/assets/firebaseClient-B8Q2FPL--v4y-trust-r1.js", "server/assets/index-MMTPd8z_-v4y-trust-r1.js", "server/assets/map-pin-l8Oy_Rp3-v4y-trust-r1.js", "server/assets/navigation-CO5d9oN5-v4y-trust-r1.js", "server/assets/package-BUraWBKW-v4y-trust-r1.js", "server/assets/paymentApi-P94e14Sf-v4y-trust-r1.js", "server/assets/plus-Br5X9t6--v4y-trust-r1.js", "server/assets/product-stories-bc220500-v4y-trust-r1.js", "server/assets/products-DDTJzgQ3-v4y-trust-r1.js", "server/assets/rotate-ccw-DQL9F9zB-v4y-trust-r1.js", "server/assets/save-Bzq3yNjr-v4y-trust-r1.js", "server/assets/star-DRsAYDnG-v4y-trust-r1.js", "server/assets/tag-DASHTBgF-v4y-trust-r1.js", "server/assets/trash-2-Bcyafx5t-v4y-trust-r1.js", "server/assets/triangle-alert-CyYC8VH9-v4y-trust-r1.js", "server/assets/truck-CCwIHnPl-v4y-trust-r1.js", "server/assets/useProductPagination-DQRotuP9-v4y-trust-r1.js"]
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
    "$extracted/admin/serve.py" "$extracted/admin/styledash_shops.py" "$extracted/admin/styledash_reviews.py" \
    "$extracted/server/serve.py" "$extracted/server/styledash_shops.py" "$extracted/server/styledash_reviews.py"
}
import_check_candidate() {
  local extracted="$1" marker role
  # both candidate servers import with the candidate shop and review code against the LIVE modules. Reads only (-B).
  # The live folder is searched AFTER the standard library.
  for role in server admin; do
  "$APP_ROOT/venv/bin/python" -I -B -c 'import importlib.util, os, sys
extracted, app, role = sys.argv[1], sys.argv[2], sys.argv[3]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
spec = importlib.util.spec_from_file_location("v4y_candidate_" + role, extracted + "/" + role + "/serve.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)
import styledash_shops, styledash_reviews
for module in (styledash_shops, styledash_reviews):
    assert os.path.realpath(module.__file__).startswith(os.path.realpath(extracted) + os.sep), module.__file__
shops = styledash_shops.ShopWorkflow
assert callable(shops.admin_set_product_trust_info) and callable(shops.admin_trust_gaps) and callable(shops.get_seller_details)
assert callable(shops.admin_set_authorised_dealer) and callable(styledash_reviews.ReviewWorkflow.eligibility)' "$extracted" "$APP_ROOT" "$role" || return 1
  done
  for marker in 'editProductTrustInfo' 'renderTrustGaps' 'renderDealers' 'photoLabels' ; do
    grep -qF -- "$marker" "$extracted/admin/admin/admin.js" || { printf 'TRUST_IMPORT_CHECK=FAIL admin.js lacks %s\n' "$marker" >&2; return 1; }
  done
  for marker in '/admin.js?v=product-trust-20261223-p3' 'data-tab="trust-gaps"' 'data-tab="dealers"' ; do
    grep -qF -- "$marker" "$extracted/admin/admin/index.html" || { printf 'TRUST_IMPORT_CHECK=FAIL the admin page lacks %s\n' "$marker" >&2; return 1; }
  done
  for marker in '/api/admin/authorised-dealers' '/api/admin/trust-gaps' '/trust-info' ; do
    grep -qF -- "$marker" "$extracted/admin/serve.py" || { printf 'TRUST_IMPORT_CHECK=FAIL admin serve.py lacks the route %s\n' "$marker" >&2; return 1; }
  done
  grep -qF -- '/api/shop-products/seller' "$extracted/server/serve.py" || { printf 'TRUST_IMPORT_CHECK=FAIL public serve.py lacks the seller route\n' >&2; return 1; }
  storefront_check_candidate "$extracted"
}
# The shop page: every new file names only new files, nothing names an old one, the page loads the new main script.
storefront_check_candidate() {
  local extracted="$1"
  python3 -I - "$extracted" "index-MMTPd8z_-v4y-trust-r1.js" <<'PY' || { printf 'TRUST_IMPORT_CHECK=FAIL the new shop page files are not consistent\n' >&2; return 1; }
import re, sys
from pathlib import Path
root, main = Path(sys.argv[1]) / "server", sys.argv[2]
assets = {p.name for p in (root / "assets").glob("*-v4y-trust-r1.*")}
assert len(assets) == 56 and main in assets, len(assets)
for name in sorted(assets):
    data = (root / "assets" / name).read_bytes()
    assert b"v4y-outpol-r1" not in data, name
    for ref in re.findall(rb'["\']\./([A-Za-z0-9_.-]+\.(?:js|css))["\']', data):
        if b"v4y-trust-r1" in ref:
            assert ref.decode() in assets, (name, ref)
page = (root / "index.html").read_bytes()
assert ('src="/assets/' + main + '"').encode() in page and b"product-assurances" not in page
PY
}
# TRUST: the two new tables are created on a COPY of the backup taken moments ago, with the new code of both services, before
# anything live is touched. Prints counts only, never a product, review or customer value. The save-and-clear round trip runs
# on the copy and is discarded with it.
migration_check() {
  local extracted="$1" source="$2" role
  for role in server admin; do
    install -m 0600 -- "$source" "$extracted/rehearsal.db" || return 1
    "$APP_ROOT/venv/bin/python" -I -B -c 'import json, os, sqlite3, sys
from pathlib import Path
extracted, app, db_path, role = sys.argv[1:5]
sys.path.insert(0, extracted + "/" + role)
sys.path.append(app + "/" + role)
try:
    import styledash_shops
    assert os.path.realpath(styledash_shops.__file__).startswith(os.path.realpath(extracted) + os.sep)
    raw = sqlite3.connect(db_path)
    counts = lambda: {t: raw.execute("SELECT COUNT(*) FROM " + t).fetchone()[0] for t in ("shop_product_submissions", "vendor_applications", "product_reviews", "orders") if raw.execute("SELECT 1 FROM sqlite_master WHERE type=? AND name=?", ("table", t)).fetchone()}
    before = counts()
    products = before.get("shop_product_submissions")
    published_before = raw.execute("SELECT COUNT(*) FROM shop_product_submissions WHERE status=?", ("PUBLISHED",)).fetchone()[0]
    tables_before = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type=?", ("table",))}
    kept_before = raw.execute("SELECT COUNT(*) FROM product_trust_info").fetchone()[0] if "product_trust_info" in tables_before else 0
    raw.close()
    store = styledash_shops.ShopWorkflow(Path(db_path))
    store = styledash_shops.ShopWorkflow(Path(db_path))  # a second start must change nothing
    raw = sqlite3.connect(db_path)
    tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type=?", ("table",))}
    assert {"authorised_dealer_settings", "product_trust_info"} <= tables
    assert counts() == before, "starting the new code changed a row count"
    assert raw.execute("SELECT COUNT(*) FROM product_trust_info").fetchone()[0] == kept_before
    assert raw.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version IN (14, 15)").fetchone()[0] == 2
    admins = [r[0] for r in raw.execute("SELECT id FROM admin_users WHERE is_active=1 ORDER BY id")]
    pids = [r[0] for r in raw.execute("SELECT id FROM shop_product_submissions WHERE status=? AND id NOT IN (SELECT product_id FROM admin_removed_shop_products) ORDER BY id", ("PUBLISHED",))]
    raw.close()
    returned, not_whole = "n/a", "n/a"
    if role == "server":
        public = store.list_published_products()
        returned = len(public)
        text = json.dumps(public)
        assert "proofReference" not in text and "updated_by" not in text and "proof_reference" not in text, "a private field reached the public product"
        not_whole = sum(1 for p in public if isinstance(p.get("price"), (int, float)) and float(p["price"]) != int(p["price"]))
    else:
        assert admins and pids, "no admin or published product to try the trust information on"
        pid = pids[0]
        empty = {"warrantyPeriod": "", "warrantyType": "", "boxContents": "", "originalityConfirmed": False, "gstBillAvailable": False, "caseSize": "", "strapMaterial": "", "waterResistance": "", "movement": "", "photoLabels": {}}
        shown = store.admin_set_product_trust_info(admins[0], pid, dict(empty, warrantyPeriod="6 months", warrantyType="seller", boxContents="Box and manual"))
        assert shown["warrantyPeriod"] == "6 months" and shown["warrantyType"] == "seller"
        cleared = store.admin_set_product_trust_info(admins[0], pid, empty)
        assert cleared["warrantyPeriod"] == "" and cleared["warrantyType"] == ""
        raw = sqlite3.connect(db_path)
        assert raw.execute("SELECT COUNT(*) FROM product_trust_info WHERE product_id=?", (pid,)).fetchone()[0] == 0, "clearing did not remove the row"
        raw.close()
        try:
            store.admin_set_product_trust_info(admins[0], pid, dict(empty, warrantyType="invented"))
        except Exception as error:
            assert getattr(error, "code", "") == "invalid_product_trust_info"
        else:
            raise AssertionError("an invented warranty type was accepted")
        store.admin_trust_gaps(admins[0])
        store.admin_authorised_dealer_overview(admins[0])
except Exception as error:
    print("TRUST_MIGRATION_CHECK=FAIL role=" + role + " " + type(error).__name__ + " " + str(error)[:120])
    raise SystemExit(1)
print(f"TRUST_MIGRATION_CHECK=OK role={role} products={products} published={published_before} public_returned={returned} prices_not_whole_rupee={not_whole} trust_rows_kept={kept_before}")' \
      "$extracted" "$APP_ROOT" "$extracted/rehearsal.db" "$role" || { rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"; return 1; }
    rm -f -- "$extracted/rehearsal.db" "$extracted/rehearsal.db-wal" "$extracted/rehearsal.db-shm"
  done
}
reference_check_candidate() {
  local relative
  # The new code reads the live GST module, and these live pages and files stay as they are. Reads only.
  for relative in "${!UNCHANGED[@]}"; do
    [ "$(sha "$APP_ROOT/$relative")" = "${UNCHANGED[$relative]}" ] || { printf 'TRUST_REFERENCE_CHECK=FAIL %s is not the pinned live file\n' "$relative" >&2; return 1; }
  done
  printf 'TRUST_REFERENCE_CHECK=OK\n'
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
  printf 'TRUST_POSTCHECK_FAILED %s: %s\n' "$number" "$what" >&2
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
db_has_trust_tables() {
  python3 -I - "$DATA_ROOT/styledash.db" <<'PY'
import sqlite3, sys
db = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True, timeout=30)
try:
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"authorised_dealer_settings", "product_trust_info"} <= tables
    assert db.execute("SELECT COUNT(*) FROM shop_schema_migrations WHERE version IN (14, 15)").fetchone()[0] == 2
finally:
    db.close()
PY
}
public_json_is_clean() {
  local body
  body="$(curl -sS --connect-timeout 2 --max-time 90 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/shop-products/published 2>/dev/null)" || return 1
  case "$body" in *'"success":true'*) ;; *) return 1 ;; esac
  case "$body" in *'"gtin":""'*|*'"mpn":""'*|*'proofReference'*|*'proof_reference'*|*'updated_by'*) return 1 ;; esac
}
# the seller route exists on the shop and answers with its own JSON error, never the page or a server error
seller_route_is_live() {
  local body
  body="$(curl -sS --connect-timeout 2 --max-time 15 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' 'http://127.0.0.1:8080/api/shop-products/seller?slug=release-check-no-such-product' 2>/dev/null)" || return 1
  case "$body" in *product_not_found*|*seller_details_unavailable*|*invalid_product_request*) return 0 ;; esac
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
  [ "$(public_hash /delivery-requests)" = "${NEW[server/index.html]}" ] || { printf 'TRUST_POSTCHECK_FAILED: the shop does not serve the new page\n' >&2; return 1; }
  # the home page is filled in by the server, so only the script it loads is compared
  grep -q -- "src=\"/assets/index-MMTPd8z_-v4y-trust-r1.js\"" <<<"$(curl -sS --connect-timeout 2 --max-time 30 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/ 2>/dev/null)" || { printf 'TRUST_POSTCHECK_FAILED: the home page does not load the new main script\n' >&2; return 1; }
  for relative in "${ADDED[@]}"; do
    case "$relative" in server/assets/*) ;; *) continue ;; esac
    [ "$(public_hash "/${relative#server/}")" = "${NEW[$relative]}" ] || { printf 'TRUST_POSTCHECK_FAILED: %s is not served as released\n' "$relative" >&2; return 1; }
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
  pc 4 "the admin service does not serve the new index.html" served_matches http://127.0.0.1:8081/ admin/admin/index.html || return 1
  pc 5 "the admin service does not serve the new admin.js" served_matches http://127.0.0.1:8081/admin.js admin/admin/admin.js || return 1
  pc 6 "the admin service is not listening on 127.0.0.1:8081 only" admin_loopback_only || return 1
  pc 7 "public /api/health did not answer 200" wait_code 200 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/api/health || return 1
  pc 8 "public /api/health JSON was not ok" health_json_ok || return 1
  pc 9 "public site exposed /admin (expected 404)" wait_code 404 -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' http://127.0.0.1:8080/admin || return 1
  pc 10 "public site exposed the trust-info route (expected 404)" wait_code 404 -X PATCH -H 'Host: vibe4you.in' -H 'X-Forwarded-Proto: https' -H 'Content-Type: application/json' --data '{}' http://127.0.0.1:8080/api/admin/shop-products/check/trust-info || return 1
  pc 11 "the public service is not active" systemctl is-active --quiet "$PUBLIC_UNIT" || return 1
  pc 12 "the tunnel is not active, or did not stay active for three checks" tunnel_steady || return 1
  pc 13 "the public service did not restart onto the new code" not_same_pid "$PUBLIC_UNIT" "$public_pid_before" || return 1
  pc 14 "the database lacks the two new tables or schema markers 14 and 15" db_has_trust_tables || return 1
  pc 15 "the public product list did not answer, or carries a blank identifier or a private field" public_json_is_clean || return 1
  pc 16 "the Merchant feed is incomplete or carries an empty barcode or model number" feed_is_complete || return 1
  pc 17 "a private file or the download guard changed" private_files_stay_private || return 1
  pc 18 "the shop page or one of its files is not served as released" storefront_checks || return 1
  pc 19 "the seller route does not answer on the shop" seller_route_is_live || return 1
  pc 20 "the dealer settings route did not answer 401 without a session" wait_code 401 http://127.0.0.1:8081/api/admin/authorised-dealers || return 1
  pc 21 "the missing-trust-info route did not answer 401 without a session" wait_code 401 http://127.0.0.1:8081/api/admin/trust-gaps || return 1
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
    printf 'TRUST_AUTO_ROLLBACK=START snapshot=%s\n' "$snapshot" >&2
    if [ "$admin_stopped" -eq 0 ] && ! admin_stop; then
      printf 'TRUST_AUTO_ROLLBACK=INCOMPLETE reason=admin_isolation_failed snapshot=%s\n' "$snapshot" >&2
    elif ! restore_snapshot "$snapshot"; then
      printf 'TRUST_AUTO_ROLLBACK=INCOMPLETE reason=snapshot_restore_failed snapshot=%s\n' "$snapshot" >&2
    elif ! admin_start; then
      printf 'TRUST_AUTO_ROLLBACK=INCOMPLETE reason=restored_admin_failed snapshot=%s\n' "$snapshot" >&2
    elif [ "$public_restarted" -eq 1 ] && ! public_restart; then
      printf 'TRUST_AUTO_ROLLBACK=INCOMPLETE reason=restored_public_failed snapshot=%s\n' "$snapshot" >&2
    elif ! verify_restored_snapshot "$snapshot"; then
      printf 'TRUST_AUTO_ROLLBACK=INCOMPLETE reason=restored_integrity_or_health_failed snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$protected_baseline" ] || ! data_unharmed "$protected_baseline" >&2; then
      printf 'TRUST_AUTO_ROLLBACK=INCOMPLETE reason=protected_data_records_missing_or_baseline_unavailable snapshot=%s\n' "$snapshot" >&2
    elif [ -z "$config_baseline" ] || [ "$config_baseline" != "$(config_digest)" ]; then
      printf 'TRUST_AUTO_ROLLBACK=INCOMPLETE reason=backup_configuration_changed snapshot=%s\n' "$snapshot" >&2
    else
      rollback_status=0
      printf 'TRUST_AUTO_ROLLBACK=PASS snapshot=%s database_restored=no\n' "$snapshot" >&2
    fi
    [ "$rollback_status" -eq 0 ] || printf 'TRUST_AUTO_ROLLBACK=MANUAL_RECOVERY_REQUIRED tunnel_follows_the_public_service=yes public_restarted_onto_new_code=%s\n' "$public_restarted" >&2
  elif [ "$status" -ne 0 ] && [ "$admin_stopped" -eq 1 ]; then
    admin_start || printf 'TRUST_ADMIN_RESTART_FAILED: start %s manually after review\n' "$ADMIN_UNIT" >&2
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
  expect_file "$here/TRUST_PREFLIGHT_READONLY.sh" || die "reviewed preflight script is missing"
  tmp="$(mktemp -d /var/tmp/v4y-trust-deploy.XXXXXXXX)"
  chmod 700 "$tmp"
  # Copy first, verify the COPIES, and only ever use the copies (no check-then-use window).
  install -m 0600 -- "$payload" "$tmp/payload.zip"
  install -m 0700 -- "$here/TRUST_PREFLIGHT_READONLY.sh" "$tmp/preflight.sh"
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
  pass "the two new tables and the trust-information round trip worked on a copy of backup $backup_stamp"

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
  printf 'TRUST_DEPLOYMENT=PASS payload_sha256=%s new_manifest_sha256=%s backup_stamp=%s rollback_snapshot=%s records_lost=no database_tables_added=authorised_dealer_settings,product_trust_info orders_changed=no product_values_changed=no\n' \
    "$EXPECTED_PAYLOAD_SHA256" "$new_manifest_sha256" "$backup_stamp" "$snapshot"
}

run_rollback() {
  local rb="$1" before config_before relative answer
  [ "${EUID:-$(id -u)}" -eq 0 ] || die "run from an interactive sudo terminal"
  require_trusted_location || return 1
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-trust-*) ;; *) die "rollback snapshot path is not one this release made" ;; esac
  rb="$(readlink -f -- "$rb")"
  case "$rb" in "$SNAPSHOT_ROOT"/v4y-trust-*) ;; *) die "resolved rollback path escaped the snapshot root" ;; esac
  [ -d "$rb" ] && [ ! -L "$rb" ] || die "rollback snapshot is unavailable or symlinked"
  (cd "$rb" && sha256sum --quiet -c SNAPSHOT.sha256) || die "rollback snapshot integrity failed"
  for relative in "${REPLACED[@]}"; do
    [ "$(sha "$rb/$relative")" = "${OLD[$relative]}" ] || die "rollback copy of $relative is not the pinned baseline"
    [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || die "current $relative is not the file this release installed"
  done
  pin_old_manifest "$rb/.migration/artifact-files-remediated.sha256" || die "rollback manifest is not a pinned baseline"
  live_manifest_is_this_release || die "the live manifest is not the one this deploy left behind (is a later release live?); nothing was changed"
  require_terminal
  IFS= read -r -p 'Type ROLLBACK TRUST RELEASE to continue: ' answer </dev/tty
  [ "$answer" = 'ROLLBACK TRUST RELEASE' ] || die "operator confirmation did not match"
  acquire_locks
  live_manifest_is_this_release || die "a later release or a change appeared; nothing was changed"
  for relative in "${!NEW[@]}"; do [ "$(sha "$APP_ROOT/$relative")" = "${NEW[$relative]}" ] || die "$relative differs from this release; rollback refused"; done
  tmp="$(mktemp -d /var/tmp/v4y-trust-rollback.XXXXXXXX)"; chmod 700 "$tmp"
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
  printf 'TRUST_ROLLBACK=PASS snapshot=%s database_restored=no database_written=no\n' "$rb"
}

[ "$#" -eq 2 ] || { printf 'usage: sudo %s --deploy /absolute/payload.zip | --rollback /absolute/snapshot\n' "$0" >&2; exit 2; }
case "$1" in
  --deploy) run_deploy "$2" ;;
  --rollback) run_rollback "$2" ;;
  *) die "unknown operation: $1" ;;
esac
