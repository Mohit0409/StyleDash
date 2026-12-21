# Runbook: admin Orders round 2 fixes (V4Y-ADMR2-20261219)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**Only the admin service restarts.** The shop and checkout keep running. Customers see nothing different.

## Read this first
- **Reviewed.** An independent Tester and an independent Security review passed the first build (reports in `reviews/TESTER.md` and `reviews/SECURITY.md`). Their findings were fixed in this build: the new "Cancel / refund" chip, the "Paid" line, and rollback on a dropped connection. A short re-check of only those changes gave Security PASS and Tester PASS WITH CONDITIONS (low; see `reviews/RECHECK.md`). Deploy inside `tmux` anyway.
- **Built on the live files of 19 December 2026** (integrity manifest `2d63885b…`). If anything else has been released since, the preflight fails: stop and have the package rebuilt.
- **One rule changes on the server:** an order being prepared can now be marked packed. Packing has a consequence that already exists: the Rs 50 COD booking amount is no longer refunded if the order is then cancelled.

## What changes in the admin
- "To confirm" counts only placed orders you can confirm. New chips: "Awaiting payment" (checkouts from the last 48 hours), "Payment review" (also a tile) and "Cancel / refund" (also a tile).
- "Today's orders" counts orders placed today, not checkouts that were started.
- **"Cancel / refund" lists orders you must decide on:** a customer asked to cancel, or a refund is still in progress or failed. Such an order is not offered "Confirm Order" and is not counted in "To confirm", so look at this chip each day. (Customers asking to cancel do not send you a notification.)
- "COD to collect" and "GST missing" leave out checkouts awaiting payment or review.
- A checkout shows one "Awaiting payment" or "Payment review required" line instead of an empty timeline. A "Paid" line appears when an online payment came later than the order. It is not shown for COD or for payments you recorded yourself.
- "Mark Packed" for orders being prepared; Cards and List highlight the same next step. A delivered or cancelled order has none. In List view a delivered COD order no longer shows "Collect" in its row; the button is still on the card.
- Filter chips wrap instead of scrolling sideways. On narrow phones they fold behind "Filters".
- Refund buttons show the exact amount.

## What changes on the server
| What | Change |
|---|---|
| Admin program | `admin/serve.py`, `admin/order_list.py` replaced |
| Admin page | `admin/admin/admin.js`, `admin.css`, `index.html` replaced |
| Integrity manifest | 5 rows updated |
| Shop, database, orders, payments, customers, products, public program, credentials, backup setup | Not touched. A fresh backup is taken first |

## Before you start
0. **The deploy takes its own backup and stops if it fails.** It needs the 4 TB drive mounted and your Windows PC (192.168.1.3) on and awake.
1. `ssh vibe4you-prod "mountpoint /mnt/vibe4you-external-backup; systemctl show vibe4you-backup.service -p ActiveState --value"` prints `... is a mountpoint` and `inactive`.
2. Quiet time, nothing else being deployed. Close admin tabs that have unsaved typing.

## Deploy (about 15 to 25 minutes, mostly the fresh backup)
**A. On your PC** (PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash-admin-orders-round2\release\admin-round2-20261219\dist
ssh vibe4you-prod "mkdir -p ~/admr2"
scp ADMR2_PAYLOAD_20261219.zip ADMR2_DEPLOY.sh ADMR2_PREFLIGHT_READONLY.sh vibe4you-prod:admr2/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/admr2            # "File exists": stop. Move the old folder away (mv /root/admr2 /root/admr2.old) and run this line again
cd /root/admr2
cp /home/vibeadmin/admr2/ADMR2_PAYLOAD_20261219.zip /home/vibeadmin/admr2/ADMR2_DEPLOY.sh /home/vibeadmin/admr2/ADMR2_PREFLIGHT_READONLY.sh /root/admr2/
ls -A                                # exactly those three names and nothing else, otherwise stop
sha256sum ADMR2_PAYLOAD_20261219.zip ADMR2_DEPLOY.sh ADMR2_PREFLIGHT_READONLY.sh
#   compare all three with the Files table ON YOUR PC; any difference: stop
chmod 0700 ADMR2_DEPLOY.sh ADMR2_PREFLIGHT_READONLY.sh
./ADMR2_PREFLIGHT_READONLY.sh /root/admr2/ADMR2_PAYLOAD_20261219.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.** If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C:
```
./ADMR2_DEPLOY.sh --deploy /root/admr2/ADMR2_PAYLOAD_20261219.zip
#   prompt:  Type RELEASE APPROVED @@PAYLOAD_SHA256@@ to continue:
```
Before it stops anything it runs the new rules over your real orders, read-only, and prints two lines: `ADMR2_ORDERS_CHECK=OK` and `ADMR2_COUNTS` (now also with `cancel_refund=N`, the number of orders waiting for your decision). The second shows your real counts, old then new (for example `to_confirm=135->12`).

Success line: `ADMR2_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no ...`. **Write down `rollback_snapshot=`.** A couple of `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `ADMR2_AUTO_ROLLBACK=PASS`: everything was put back.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (admin)
Close old admin tabs, open a new one and sign in.
1. The menu badge, the "To confirm" tile and the "To confirm" chip show the same number, and the list it opens has that many.
2. Open "Awaiting payment", "Payment review", "Cancel / refund" and "Today's orders": each list matches its number.
3. An order being prepared offers "Mark Packed". Press it only on an order you are really packing.
4. On your phone: "Filters" opens the chips and nothing scrolls sideways.
5. Print one label.

## If something is wrong
```
cd /root/admr2 && ./ADMR2_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK ADMR2 RELEASE to continue:
```
It refuses, changing nothing, if a later release has been deployed. Success line: `ADMR2_ROLLBACK=PASS ...`. Reload the admin page afterwards. Orders already marked packed stay packed.

**If the connection or power drops in the middle of a deploy** and the admin page does not start, run nothing else: `--rollback` refuses a half-finished install. Keep the output and the folder `/var/backups/vibe4you-production/release-snapshots/v4y-admr2-*` and get the old files restored by hand from it. Do not restart the public service while it is in this state: it checks the whole file list each time it starts.

## Files
| File | SHA-256 |
|---|---|
| ADMR2_PAYLOAD_20261219.zip | `@@PAYLOAD_SHA256@@` |
| ADMR2_DEPLOY.sh | `@@DEPLOY_SHA256@@` |
| ADMR2_PREFLIGHT_READONLY.sh | `@@PREFLIGHT_SHA256@@` |

How it was made: the scripts are the 18 December admin release scripts with the shop steps removed. Rehearsed offline against copies of the live admin files and checked in a browser with made-up data. Not rehearsed on a test VM.
