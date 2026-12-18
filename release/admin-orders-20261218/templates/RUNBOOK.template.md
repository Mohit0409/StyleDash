# Runbook: admin Orders list and Delivery Requests page (V4Y-ADMORD-20261218)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**Only the admin service restarts.** The shop and checkout keep running; the new Delivery Requests page appears on the next page load.

## Read this first
- Deploy only if both `reviews/TESTER.md` and `reviews/SECURITY.md` say PASS **for the hashes in the Files table below**.
- **Built on the live files of 18 December 2026** (integrity manifest `42e0f2cf…`). If anything else has been released since, the preflight fails: stop and have the package rebuilt.
- **This package also carries the Delivery Requests redesign** (commit `3d8d5ce`, branch `dev/delivery-requests-ux-20261218`). Do not release that separately.
- **One sentence on the new page is not always true:** "If money is deducted but the order doesn't confirm, it's refunded automatically." When a payment succeeds but stock cannot be confirmed, the order waits for your review and you refund it yourself. Change the sentence first if you do not want to promise this.
- **If you cancel an unpaid order made from a delivery request, the customer can no longer pay it from the new page.** It moves to "Past requests" as cancelled. The old page still showed the Pay button.

## What changes in the admin
- Orders: 25 per page (50 or 100 if you choose), search as you type over all orders, quick filters with counts (pinned with the search while you scroll), date ranges, a strip with today's orders and COD to collect.
- Order cards: shorter, with a status timeline, one clear next-step button, the rest under "More".
- A confirmation before cancelling, refunding or marking money collected.
- Menu in groups; on a phone it opens from the button.
- "No bill" / "Bill linked" badge for supplier bills, and a filter for orders without one.
- Printable 50 × 75 mm parcel labels, one or many.
- Payment, refund, cancellation, COD, GST, order total and tracking code are not changed.

## What customers see
Only the Delivery Requests page (`/delivery-requests`) looks different: new cards with progress steps, price breakdown, the payment buttons, "Ask about this order" on WhatsApp, and past requests folded away. The buttons call the same payment, cash on delivery and cancel code as before.

## What changes on the server
| What | Change |
|---|---|
| Admin program | `admin/serve.py` replaced, `admin/order_list.py` added |
| Admin page | `admin/admin/admin.js`, `admin.css`, `index.html` replaced |
| Shop page | `server/index.html` replaced (it now loads the new main file) |
| Shop page files | 56 added to `server/assets` with new names (browsers keep these files for a year); the old ones stay |
| Integrity manifest | 5 rows updated, 57 added |
| Database, orders, payments, customers, products, public program, credentials, backup setup | Not touched. A fresh backup is taken first |

## Before you start
0. **On 18 December the 10:30 IST backup failed**, and the 4 TB USB backup drive was attached but not mounted after disconnecting. Get one successful backup before anything else, or the deploy stops at its backup step.
1. `ssh vibe4you-prod "systemctl show vibe4you-backup.service -p Result -p ActiveState --value"` prints `success` and `inactive`. The deploy stops if the backup fails, so the USB backup drive must be detected and your Windows PC (second backup copy) on, awake and connected.
2. Quiet time, nothing else being deployed. Close admin tabs that have unsaved typing.

## Deploy (about 15 to 25 minutes, mostly the fresh backup)
**A. On your PC** (PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\admin-orders-improvements\release\admin-orders-20261218\dist
ssh vibe4you-prod "mkdir -p ~/admord"
scp ADMORD_PAYLOAD_20261218.zip ADMORD_DEPLOY.sh ADMORD_PREFLIGHT_READONLY.sh vibe4you-prod:admord/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
mkdir -m 0700 /root/admord          # "File exists": stop. Move the old folder away (mv /root/admord /root/admord.old) and run this line again
cd /root/admord
cp /home/vibeadmin/admord/ADMORD_PAYLOAD_20261218.zip /home/vibeadmin/admord/ADMORD_DEPLOY.sh /home/vibeadmin/admord/ADMORD_PREFLIGHT_READONLY.sh /root/admord/
ls -A                                # exactly those three names and nothing else, otherwise stop
sha256sum ADMORD_PAYLOAD_20261218.zip ADMORD_DEPLOY.sh ADMORD_PREFLIGHT_READONLY.sh
#   compare all three with the Files table ON YOUR PC; any difference: stop
chmod 0700 ADMORD_DEPLOY.sh ADMORD_PREFLIGHT_READONLY.sh
./ADMORD_PREFLIGHT_READONLY.sh /root/admord/ADMORD_PAYLOAD_20261218.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.**

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C:
```
./ADMORD_DEPLOY.sh --deploy /root/admord/ADMORD_PAYLOAD_20261218.zip
#   prompt:  Type RELEASE APPROVED @@PAYLOAD_SHA256@@ to continue:
```
Before it stops anything it checks that the new code imports on the server and runs the new list rules over your real orders, read-only (`ADMORD_ORDERS_CHECK=OK`).

Success line: `ADMORD_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no ...`. **Write down `rollback_snapshot=`.** A couple of `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `ADMORD_AUTO_ROLLBACK=PASS`: everything was put back.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (admin)
Close old admin tabs, open a new one, sign in and press Ctrl+F5. **An admin page left open from before the deploy shows only the first 25 orders until it is reloaded.**
1. Orders opens with 25 orders and page numbers. The order total matches the number of orders you expect.
2. Search a customer's name, then a phone number: the right order appears.
3. Open each quick filter; the number on it matches the list.
4. On one card: WhatsApp, Edit Address, Add/Edit Tracking ID, Payment Receipt (PDF) and Keep order (if shown) are still there.
5. Print one label and scan its QR code with your phone.
6. On your phone: the menu opens and closes, and nothing scrolls sideways.

## Browser check (shop)
Sign in on vibe4you.in as a test customer who has delivery requests, on your phone and on a computer.
1. The home page, a product page and the cart still work.
2. Delivery Requests shows your requests; the amounts equal the quotes in the admin.
3. On a quoted request, the pay button opens the payment window. Close it without paying.
4. "Ask about this order" opens WhatsApp to the right number (80858 10758). "Can't find a product? Request it" is in the page footer, not inside a card.
Do not press the cash on delivery or cancel buttons on a real customer's request.

## If something is wrong
```
cd /root/admord && ./ADMORD_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK ADMORD RELEASE to continue:
```
Run nothing else on the server while a rollback is in progress. It refuses, changing nothing, if a later release has been deployed. Success line: `ADMORD_ROLLBACK=PASS ...`. Reload the admin page afterwards. A rollback also removes the new shop page files: a customer who already has the new page open may need to reload it. If the shop page is changed and released again later, it needs new file names.

**If a deploy was rolled back** (`ADMORD_AUTO_ROLLBACK=PASS`, or by hand), do not run this package again: have it rebuilt with new shop file names. Some browsers may remember a removed file as missing for a year.

**If the connection or power drops in the middle of a deploy** and the admin page or the shop does not start (the shop checks the whole file list each time it starts), run nothing else: `--rollback` refuses a half-finished install. Keep the output and the folder `/var/backups/vibe4you-production/release-snapshots/v4y-admord-*` and get the old files restored by hand from it. Running step C inside `tmux` protects against a dropped connection.

## Files
| File | SHA-256 |
|---|---|
| ADMORD_PAYLOAD_20261218.zip | `@@PAYLOAD_SHA256@@` |
| ADMORD_DEPLOY.sh | `@@DEPLOY_SHA256@@` |
| ADMORD_PREFLIGHT_READONLY.sh | `@@PREFLIGHT_SHA256@@` |

How it was made: the scripts come from the 4 December admin-only release script with the later hardenings of 16 December. The shop page files are copies of the live ones with new names, plus the new page. Checked offline against copies of the live files and in a browser with made-up data; the new Python compiles with the server's Python. Not rehearsed on a test VM.
