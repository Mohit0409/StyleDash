# Runbook: no shop name, address or phone on product pages (V4Y-SELLER-20261224)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**This release is CODE ONLY.** No product, order, review, price, table or setting is created, changed or deleted. The stored-data cleanup (descriptions, names, two phone numbers) is a separate release and is not in this package.

**BOTH services restart** (the shop for about a minute, then the admin). Customers may see a short error during that minute. The Cloudflare tunnel follows the shop service, and the script also starts it explicitly and waits until it stays active.

## Read this first
- **Built on the live files after the 23 December product-trust release** (integrity manifest `0530dc19…`). The preflight and the deploy stop, changing nothing, if the live manifest is anything else (another release went live first). Then tell me and I rebuild on the new manifest.
- **Reviewed:** see the review notes handed over with this package. The deploy and rollback flow was rehearsed offline against a copy of the live layout (clean run, automatic rollback after failed checks, a service that does not start, a dropped connection, a kill, Ctrl+C, the refusals, and the manual rollback).
- **Old files stay.** The 56 shop page files are added again under new names (`…-v4y-seller-r1.*`) plus a new Deals overlay (`v4y-deals-20261224-r1.js`). Nothing old is removed, so an open browser tab keeps working, and a rollback only has to put the old `index.html` back.
- **The product list is deliberately unchanged** (search by shop name, the Deals "two per shop" rule and shop pages need its shop fields). Only the single-product and related-products answers lose the shop fields.

## What changes
| Where | Change |
|---|---|
| Shop, every product page | No "Seller details" link or panel; no "Local Shop" badge (main photo, related products and product cards everywhere); trust box says "Sold and supported by Vibe4You, Neemuch"; structured data seller is Vibe4You; a brand that is the shop's own name is not shown; shop name and phone are cut from the displayed description. |
| Shop, Deals box | No shop name in "Deals you may like" (the offers answer no longer sends it). |
| Public server | `/api/shop-products/published?slug=` and `/api/shop-products/similar` leave out `storeName`, `storeSlug`, `vendorId`, `badge`; the seller route answers 404 (`SELLER_DETAILS_LINK` is off by default; only `STYLEDASH_SELLER_DETAILS_LINK=on` brings it back). |
| Admin, orders, supplier bills, GST, shop pages, shop search, footer | Not touched. |
| Integrity manifest | 5 rows updated, 57 rows added. |

## Before you start
0. **The deploy takes its own backup and stops if it fails.** It needs the 4 TB drive mounted and your Windows PC (192.168.1.3) on and awake.
1. `ssh vibe4you-prod "mountpoint /mnt/vibe4you-external-backup; systemctl show vibe4you-backup.service -p ActiveState --value"` prints `... is a mountpoint` and `inactive`.
2. Quiet time, nothing else being deployed.

## Deploy (about 20 to 30 minutes, mostly the fresh backup)
**A. The three files are already on the server** in `~/seller-20261224` (if you are staging yourself, on your PC in PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\seller-details-20261224\release\seller-details-20261224\package\dist
ssh vibe4you-prod "mkdir -p ~/seller-20261224"
scp SELLER_PAYLOAD_20261224.zip SELLER_DEPLOY.sh SELLER_PREFLIGHT_READONLY.sh vibe4you-prod:seller-20261224/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/seller-20261224     # "File exists": stop. Move the old folder away and run this line again
cd /root/seller-20261224
cp /home/vibeadmin/seller-20261224/SELLER_PAYLOAD_20261224.zip /home/vibeadmin/seller-20261224/SELLER_DEPLOY.sh /home/vibeadmin/seller-20261224/SELLER_PREFLIGHT_READONLY.sh /root/seller-20261224/
ls -A                                   # exactly those three names and nothing else, otherwise stop
sha256sum SELLER_PAYLOAD_20261224.zip SELLER_DEPLOY.sh SELLER_PREFLIGHT_READONLY.sh
#   compare all three with the Files table below; any difference: stop
chmod 0700 SELLER_DEPLOY.sh SELLER_PREFLIGHT_READONLY.sh
./SELLER_PREFLIGHT_READONLY.sh /root/seller-20261224/SELLER_PAYLOAD_20261224.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.** If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C and do not press arrow keys at the prompt:
```
./SELLER_DEPLOY.sh --deploy /root/seller-20261224/SELLER_PAYLOAD_20261224.zip
#   prompt:  Type RELEASE APPROVED f1ea298b1822018e2dc23846f8e72399e75cdc78a93244e9c39223b325e76a7f to continue:
```
After you type the phrase the script takes the fresh backup and prints `SELLER_MIGRATION_CHECK=OK role=server …` and `role=admin …` for a COPY of that backup. Nothing live has been stopped or changed until those two lines appear.

Success line: `SELLER_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no database_changed=no ...`. **Write down `rollback_snapshot=`.** A few `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `SELLER_AUTO_ROLLBACK=PASS`: the code was put back; the deploy can be run again once the cause is understood.
- If a run was killed hard (`kill -9`) the folder `/run/v4y-seller.lock` can be left behind and the next run stops with "another run of this release holds /run/v4y-seller.lock" (a reboot clears it). Check that no `SELLER_DEPLOY.sh` process is running first.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (after the deploy, private window, phone and desktop)
1. A watch, a shirt and a "Deals" product (for example a Casio or Timex from Prime Time): the trust box starts "Sold and supported by Vibe4You, Neemuch"; no "Seller details"; no "Local Shop" badge on the photo or on the related products; no shop name anywhere on the page (use "view source" and search for the shop's name).
2. "Deals you may like" shows products and prices without a shop name.
3. Add to cart, open the cart and checkout: the same products, no shop name; **do not place a real order** unless you want one.
4. Search for a shop name (for example "Prime Time") and open a shop page: the shop's products still appear.
5. Footer still shows Vibe4You's name, address, phone and email.
6. Admin: the Orders and Delivery Requests pages still show each order's shop.

## If something is wrong
```
cd /root/seller-20261224 && ./SELLER_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK SELLER RELEASE to continue:
```
It refuses, changing nothing, if a later release has been deployed. Success line: `SELLER_ROLLBACK=PASS ...`. The new page files stay on the server unused; the old page files were never removed, so the shop returns to exactly the previous pages (including the seller link and the shop names, as before).

**If the connection or power drops in the middle of a deploy** and a page does not load, run nothing else: `--rollback` refuses a half-finished install. Keep the output and the newest folder in `/var/backups/vibe4you-production/release-snapshots/`.

## Files
| File | SHA-256 |
|---|---|
| SELLER_PAYLOAD_20261224.zip | `f1ea298b1822018e2dc23846f8e72399e75cdc78a93244e9c39223b325e76a7f` |
| SELLER_DEPLOY.sh | `b47dabb4118b99c8ed31949789a41fd801f130380baa18d2693274f67ee207e8` |
| SELLER_PREFLIGHT_READONLY.sh | `f2f081b8738c2843becc73ce609d2175d5bea526cddeaef980bd6d64f69646e3` |

How it was made: the scripts are the 23 December trust scripts (themselves the 22 December WATCHIDS scripts) with exact-match edits (new code and storefront checks, a check on a backup copy, new post-checks), see `derive_templates.py`. Source commit `c7cb66d`.
