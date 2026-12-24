# Runbook: admin Edit Order, swap the product on an order that is not shipped (V4Y-EDITORDER-20261224)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**This release is CODE ONLY.** No product, order, review, price, table or setting is created, changed or deleted by the deploy. Nothing changes on the customer's shop. An order only changes when an admin presses **Edit Order** and saves.

**BOTH services restart** (the shop for about a minute, then the admin), as in the releases before it. Customers may see a short error during that minute. The Cloudflare tunnel follows the shop service, and the script also starts it explicitly and waits until it stays active.

## Read this first
- **Built on the live files after the seller-details release** (integrity manifest `375e33ad…`). The preflight and the deploy stop, changing nothing, if the live manifest is anything else (another release went live first). Then tell me and I rebuild on the new manifest.
- **3 admin files are replaced, none is added:** `admin/serve.py`, `admin/order_changes.py`, `admin/admin/admin.js`. Integrity manifest: 3 rows updated.
- **Rehearsed with production-sized data** (a shop list of several MB), against a copy of the live layout: clean run, automatic rollback after failed checks, a service that does not start, a dropped connection, a kill, Ctrl+C, the refusals and the manual rollback. The new order code was also tested against the exact live bytes plus this change.
- **Reviews (Security and Tester): no blockers, both PASS WITH CONDITIONS.** Two conditions are yours, not code:
  1. **GST class of the new watch.** An edited order's GST is worked out again from the GST registry using the ORDER date (20 Dec 2026). If CASIO F-91W-1 has no approved HSN and rate dated on or before 20 Dec, the order card shows "GST Verification Required" (never a silent zero). Before or after the swap, check the new watch has an approved GST class that covers 20 Dec (the registry has an "apply to past orders" path), then look at the GST badge on the order card.
  2. **Billing Audit preview** (admin, read-only) reads the saved tax of the order, so for an edited order it shows 0 output GST instead of "verification required" until the GST screens are used. Same as outside-delivery orders today. Do not use that preview for this order.
  Also: the order keeps the OLD line price even if the new watch is listed at another price (that is the intent: the total stays Rs 1196); a seller bill or cost already saved on the order stays attached to the old shop; a swap raises no low-stock alert.
- **GST of an edited order.** Saving Edit Order clears that order's saved GST snapshot and sets its stored tax to 0 with the invoice snapshot "unavailable"; every screen then works GST out again for the NEW product from the rates approved on the order date. The old values are kept in the order's history. If a supplier bill or cost is already saved on the order, check it afterwards.

## What changes
| Where | Change |
|---|---|
| Admin, Orders | New **Edit Order** button (next to Edit Address) on placed, confirmed, preparing and packed orders. Search the new product, give a reason, save. |
| What stays the same on the order | Quantity, price, total, payment, tracking ID, status, delivery address. |
| What moves | Stock: the old product goes back, the new one comes out. The linked outside-delivery request follows. The history records who changed what and why; the customer sees that the product changed, not your reason. |
| Refused (nothing changes) | Shipped or out-for-delivery, refunded or refund pending, cancellation requested, tax invoice already issued, Try at Home or exchange orders, a product not in stock, not for sale, or not marked for delivery outside Neemuch when the order is an outside delivery. |
| Shop, product pages, Deals, search, seller release | Not touched. |

## Before you start
0. **The deploy takes its own backup and stops if it fails.** It needs the 4 TB drive mounted and your Windows PC (192.168.1.3) on and awake.
1. `ssh vibe4you-prod "mountpoint /mnt/vibe4you-external-backup; systemctl show vibe4you-backup.service -p ActiveState --value"` prints `... is a mountpoint` and `inactive`.
2. Quiet time, nothing else being deployed.

## Deploy (about 20 to 30 minutes, mostly the fresh backup)
**A. The three files are already on the server** in `~/editorder-20261224` (if you are staging yourself, on your PC in PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\edit-order-20261224\release\edit-order-20261224\package\dist
ssh vibe4you-prod "mkdir -p ~/editorder-20261224"
scp EDITORDER_PAYLOAD_20261224.zip EDITORDER_DEPLOY.sh EDITORDER_PREFLIGHT_READONLY.sh vibe4you-prod:editorder-20261224/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/editorder-20261224     # "File exists": stop. Move the old folder away and run this line again
cd /root/editorder-20261224
cp /home/vibeadmin/editorder-20261224/EDITORDER_PAYLOAD_20261224.zip /home/vibeadmin/editorder-20261224/EDITORDER_DEPLOY.sh /home/vibeadmin/editorder-20261224/EDITORDER_PREFLIGHT_READONLY.sh /root/editorder-20261224/
ls -A                                   # exactly those three names and nothing else, otherwise stop
sha256sum EDITORDER_PAYLOAD_20261224.zip EDITORDER_DEPLOY.sh EDITORDER_PREFLIGHT_READONLY.sh
#   compare all three with the Files table below; any difference: stop
chmod 0700 EDITORDER_DEPLOY.sh EDITORDER_PREFLIGHT_READONLY.sh
./EDITORDER_PREFLIGHT_READONLY.sh /root/editorder-20261224/EDITORDER_PAYLOAD_20261224.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.** If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C and do not press arrow keys at the prompt:
```
./EDITORDER_DEPLOY.sh --deploy /root/editorder-20261224/EDITORDER_PAYLOAD_20261224.zip
#   prompt:  Type RELEASE APPROVED @@PAYLOAD_SHA256@@ to continue:
```
After you type the phrase the script takes the fresh backup and prints `EDITORDER_REFERENCE_CHECK=OK` and `EDITORDER_MIGRATION_CHECK=OK tables=N database_changed=no`. Nothing live has been stopped or changed until those lines appear.

Success line: `EDITORDER_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no database_changed=no ...`. **Write down `rollback_snapshot=`.** A few `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `EDITORDER_AUTO_ROLLBACK=PASS`: the code was put back; the deploy can be run again once the cause is understood.
- If a run was killed hard (`kill -9`) the folder `/run/v4y-editorder.lock` can be left behind and the next run stops with "another run of this release holds /run/v4y-editorder.lock" (a reboot clears it). Check that no `EDITORDER_DEPLOY.sh` process is running first.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (after the deploy, signed in to admin, hard refresh with Ctrl+F5)
1. Admin, Orders: a placed, confirmed, preparing or packed order has **Edit Order** next to **Edit Address**. A shipped, refunded or cancellation-requested order does not.
2. Press Edit Order on an order but **cancel the dialog**: nothing changes.
3. For the real change (order `SD-20261220-DA9620`, CASIO F-91WM-1B to CASIO F-91W-1): the new watch must be in stock, and marked for delivery outside Neemuch if the order is an outside delivery. Do **not** set the order to "Out for Delivery" before this, because that locks the product. Edit Order, search `F-91W-1`, choose it, give the reason, save. The total, payment and tracking ID stay the same; the History shows the change.
4. `SD-20261220-35533B` already shows CASIO MRW-200H-1BV: it needs no change.
5. The customer's shop (product pages, Deals, search) looks exactly as before.

## If something is wrong
```
cd /root/editorder-20261224 && ./EDITORDER_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK EDITORDER RELEASE to continue:
```
It refuses, changing nothing, if a later release has been deployed. Success line: `EDITORDER_ROLLBACK=PASS ...`. A rollback puts the 3 old files and the old manifest back; **an order that was already edited keeps its new product** (the rollback does not touch orders), and its History still shows the change.

**If the connection or power drops in the middle of a deploy** and a page does not load, run nothing else: `--rollback` refuses a half-finished install. Keep the output and the newest folder in `/var/backups/vibe4you-production/release-snapshots/`.

## Files
| File | SHA-256 |
|---|---|
| EDITORDER_PAYLOAD_20261224.zip | `@@PAYLOAD_SHA256@@` |
| EDITORDER_DEPLOY.sh | `@@DEPLOY_SHA256@@` |
| EDITORDER_PREFLIGHT_READONLY.sh | `@@PREFLIGHT_SHA256@@` |

How it was made: the scripts are the 23 December trust scripts (themselves the 22 December WATCHIDS scripts) with exact-match edits (new code checks, a check on a backup copy, new post-checks), see `derive_templates.py`. Source commit `@@COMMIT@@`.
