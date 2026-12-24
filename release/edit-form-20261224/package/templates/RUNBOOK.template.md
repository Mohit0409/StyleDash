# Runbook: admin one Edit form, new-product pricing with a pending balance (V4Y-EDITFORM-20261224)

For the owner, who runs the root steps on the server. **Nothing here has been run on production.** The deploy script asks for an exact phrase that only the owner types.

**This release is CODE ONLY.** No product, order, review, price, table or setting is created, changed or deleted by the deploy. An order only changes when an admin saves the Edit form, records a payment or records a return.

**BOTH services restart** (the shop for about a minute, then the admin), as in the releases before it. Customers may see a short error during that minute. The Cloudflare tunnel follows the shop service, and the script also starts it explicitly and waits until it stays active.

## Read this first
- **Built on the live files after the Edit Order release** (integrity manifest `683df751…`). The preflight and the deploy stop, changing nothing, if the live manifest is anything else (another release went live first). Then tell me and I rebuild on the new manifest.
- **12 files are replaced, 58 are added.** Replaced: admin `serve.py`, `order_changes.py`, `order_list.py`, `order_profit.py`, `receipt_pdf.py`, `cashfree_payments.py`, `admin/admin.js`, `admin/index.html`; shop `serve.py`, `receipt_pdf.py`, `cashfree_payments.py`, `index.html`. Added: `order_money.py` (in `admin/` and in `server/`, identical) and the 56 shop page files renamed `*-v4y-editform-r1.*` (the old ones stay, so a tab that is already open keeps working). Two of the 56 are changed (the customer's Orders and Track Order pages); the others are the live files under a new name, because a page file is named after the files it loads.
- **Tests and checks done offline:** the new backend tests, the existing order tests compared with the failures that existed before (28 already failing on the unchanged code, none new), the admin page driven in a real browser on a throwaway server at phone and desktop width, the customer pages driven in a real browser (made-up orders, nothing real read or written), and the whole deploy script rehearsed against a copy of the live layout with production-sized data (clean run, automatic rollback after failed checks, a service that does not start, a dropped connection, a kill, Ctrl+C, the refusals and the manual rollback).
- **Reviews:** the first Tester and Security reviews (offline) both returned **FAIL on one defect**: a misplaced `else` in the Month-end / CA pack code blanked the payment reference and gateway ids of ordinary orders. It is fixed and now has a regression test. Security also found five smaller points, all fixed: money could be recorded while a gateway refund was on its way; a payment or return could be dated before the order; one UPI reference could be both a return and a payment; a Cashfree/Razorpay order that took a balance payment could not be settled from the screen (it can now: record the balance given back, then refund the gateway payment); the audit entry lacked payment details. Tester minors fixed: a cash return reference could be reused on the same order. Left as designed: "Update to current price" also works when the product has since been unpublished (the order already holds it). **Second, narrower review of only those fixes: Tester PASS (no blockers); Security PASS WITH CONDITIONS.** The one condition (MEDIUM) was that the Cashfree refund itself had no check under the store lock, so a balance payment or return saved in the instant between the admin check and the refund could slip through; `cashfree_payments.py` now refuses (`gateway_refund_blocked`) under the same lock, with a test (this is why it is one of the replaced files). **That last small change was tested but not given a third review.** Known and accepted, low: (1) if the owner hand-returns part of the ORIGINAL gateway money (only possible after a price cut), the order can no longer be cancelled from the screen; settle it by hand with me; (2) the 50-entry cap on payments is not enforced for the pay-now box inside Edit (each Edit adds at most one); (3) an identical retry of a saved return after the order has closed is refused (`order_closed`) instead of answered "already saved" (nothing is duplicated).

## What changes
| Where | Change |
|---|---|
| Admin, Orders | **One Edit button** replaces Edit Order and Edit Address (also on Outside Delivery cards). One form with Product and Delivery address; change either or both, one reason, saved all or nothing. Every address rule is kept (PIN and zone, map pin, state change and GST, linked delivery request, withdrawing a cancellation request). |
| Product price | The new product's **current** price x quantity, plus the delivery charge already on the order. Discount and other fees stay. Before saving you see old total, new total, already paid and the difference. GST is worked out again on the new total with the order date. |
| Price higher | You are asked "Has the customer paid the pending Rs X?". Yes: method, date, reference (UTR / bank id / unique cash receipt id) and a tick that the money was checked; it is saved as a **separate payment**. Not yet: saved as **Rs X pending**, shown on the card, the list and the filter **Balance pending**, with a **Record pending payment** button. A pending order never shows plain "paid" (the badge says "part paid"). |
| Price lower | The order shows **Rs X to return**, filter **To return**, button **Record return** (method, date, reference). **Nothing is ever sent or refunded automatically.** Until the return is recorded the product cannot be changed again. |
| Same product, new price | In the form choose **Update to current price**: the product and stock are not touched, only the price. |
| Parcel label | Shows **PENDING Rs X** instead of "Collect nothing" while a balance is pending. |
| Out for Delivery / Delivered | A pending balance shows a warning; you can continue. |
| Customer's order page and Track Order | Show the new total, "Paid so far" and "Still to pay" (or "Will be returned to you"). No reason, method or reference is ever shown. |
| Orders not paid yet (COD, payment pending) | Only the total changes; for COD the amount to collect is the new total minus any advance. |
| Reports | A balance payment counts in the month it was **received** in the external payments report; Month-end Bills, receipt and profit use the new total and the money really received. |
| Shop, product pages, Deals, search | Not touched. |

## How the money is kept (read once)
- The **original payment record is never edited** (the external payment, the Cashfree/Razorpay ids and amounts, and the order's `amount` stay exactly as they were). Later money is added as separate entries on the order: `balancePayments` and `customerReturns`. Paid, pending and to-return are always worked out from the entries.
- **Cashfree / Razorpay refunds and checks keep using the amount originally charged.** If an order has a balance payment or a return, the online refund buttons refuse; refund it by hand with **Refund & Cancel** (external payments), which must equal everything received (original + balance payments - returns).
- **Cancel (no refund) & replace** is refused for an order whose price was changed after payment.
- A reference can only be used once across all orders (original and balance payments); a double click records once.
- Orders whose payment has not been received (status "payment pending") stay blocked for editing, as before.

## What a rollback does to orders that were edited after this deploy
A rollback restores **code only**; it never touches orders. An order that was edited, got a balance payment or got a return recorded **keeps** its new product, new total and its saved entries. The old code does not know those entries, so on such an order:
- the card shows the new total, but **no pending or to-return amount** and no Record button; the order looks fully paid at the new total;
- the label says "Collect nothing" again;
- the customer's page shows the new total without the paid and pending lines.
So before a rollback, note every order that shows "pending" or "to return" (filters **Balance pending** and **To return**). After a rollback do not rely on the screen for those orders; the saved figures stay in the order data and the deploy can be run again later (it is safe to redeploy), after which they show again. Orders that were not touched are unaffected.

## Before you start
0. **The deploy takes its own backup and stops if it fails.** It needs the 4 TB drive mounted and your Windows PC (192.168.1.3) on and awake.
1. `ssh vibe4you-prod "mountpoint /mnt/vibe4you-external-backup; systemctl show vibe4you-backup.service -p ActiveState --value"` prints `... is a mountpoint` and `inactive`.
2. Quiet time, nothing else being deployed.

## Deploy (about 20 to 30 minutes, mostly the fresh backup)
**A. The three files are already on the server** in `~/editform-20261224` (if you are staging yourself, on your PC in PowerShell):
```
cd C:\movieXsuggestion\MyProject\StyleDash\.worktrees\edit-form-20261224\release\edit-form-20261224\package\dist
ssh vibe4you-prod "mkdir -p ~/editform-20261224"
scp EDITFORM_PAYLOAD_20261224.zip EDITFORM_DEPLOY.sh EDITFORM_PREFLIGHT_READONLY.sh vibe4you-prod:editform-20261224/
```
**B. On the server, in a root shell.** Run one line at a time:
```
ssh -t vibe4you-prod
sudo -i
tmux
mkdir -m 0700 /root/editform-20261224     # "File exists": stop. Move the old folder away and run this line again
cd /root/editform-20261224
cp /home/vibeadmin/editform-20261224/EDITFORM_PAYLOAD_20261224.zip /home/vibeadmin/editform-20261224/EDITFORM_DEPLOY.sh /home/vibeadmin/editform-20261224/EDITFORM_PREFLIGHT_READONLY.sh /root/editform-20261224/
ls -A                                   # exactly those three names and nothing else, otherwise stop
sha256sum EDITFORM_PAYLOAD_20261224.zip EDITFORM_DEPLOY.sh EDITFORM_PREFLIGHT_READONLY.sh
#   compare all three with the Files table below; any difference: stop
chmod 0700 EDITFORM_DEPLOY.sh EDITFORM_PREFLIGHT_READONLY.sh
./EDITFORM_PREFLIGHT_READONLY.sh /root/editform-20261224/EDITFORM_PAYLOAD_20261224.zip     # last line: PREFLIGHT_RESULT pass=N fail=0 skip=0
```
The preflight only reads. **Any `FAIL`: stop and keep the output.** If the connection drops: `ssh -t vibe4you-prod`, `sudo -i`, `tmux attach`.

**C. Deploy** (same root shell). You type the phrase yourself; do not press Ctrl+C and do not press arrow keys at the prompt:
```
./EDITFORM_DEPLOY.sh --deploy /root/editform-20261224/EDITFORM_PAYLOAD_20261224.zip
#   prompt:  Type RELEASE APPROVED @@PAYLOAD_SHA256@@ to continue:
```
After you type the phrase the script takes the fresh backup and prints `EDITFORM_REFERENCE_CHECK=OK` and `EDITFORM_MIGRATION_CHECK=OK tables=N database_changed=no`. Nothing live has been stopped or changed until those lines appear.

Success line: `EDITFORM_DEPLOYMENT=PASS ... rollback_snapshot=... records_lost=no database_changed=no ...`. **Write down `rollback_snapshot=`.** A few `curl: (7)` lines during the restart are normal.

Any other ending: stop and keep the output.
- `EDITFORM_AUTO_ROLLBACK=PASS`: the code was put back; the deploy can be run again once the cause is understood.
- If a run was killed hard (`kill -9`) the folder `/run/v4y-editform.lock` can be left behind and the next run stops with "another run of this release holds /run/v4y-editform.lock" (a reboot clears it). Check that no `EDITFORM_DEPLOY.sh` process is running first.
- A known false alarm: the data guard can report a lost `customer_auth_identities` record when a customer signed in or out during the deploy.

**D. Check** (same root shell):
```
systemctl is-active vibe4you-production-admin vibe4you-production-public vibe4you-cloudflared     # active x3
cd /opt/vibe4you-production && sha256sum --quiet -c .migration/artifact-files-remediated.sha256      # no output = all files verify
```

## Browser check (after the deploy, signed in to admin, hard refresh with Ctrl+F5)
1. Admin, Orders: every editable order has ONE **Edit** button (no Edit Order / Edit Address). Press it on any order and **cancel**: nothing changes.
2. **The real fix, order `SD-20261220-DA9620`** (CASIO F-91W-1 booked at Rs 1195 + Rs 1 delivery = Rs 1196 paid; current price Rs 1295): do **not** set it Out for Delivery first. Edit, **What to do with the product: Update to current price**, give the reason, Review. The review must say: old total Rs 1196, new total Rs 1296, already paid Rs 1196, difference +Rs 100, no stock moves. Answer **Not yet (save with Rs 100 pending)** or, if the customer has paid, **Yes** and give the payment details. The card then shows **Rs 100 pending** and **Record pending payment**.
3. `SD-20261220-35533B` already shows the right watch: **do not touch it.**
4. Open the customer's own Orders page (a test account) for a repriced order: it shows the new total, "Paid so far" and "Still to pay".
5. The customer shop (product pages, Deals, search) looks exactly as before.

## If something is wrong
```
cd /root/editform-20261224 && ./EDITFORM_DEPLOY.sh --rollback <rollback_snapshot path from step C>
#   prompt: Type ROLLBACK EDITFORM RELEASE to continue:
```
It refuses, changing nothing, if a later release has been deployed. Success line: `EDITFORM_ROLLBACK=PASS ...`. It puts the 10 old files and the old manifest back and removes the 2 `order_money.py`; **read "What a rollback does to orders that were edited" above first.**

**If the connection or power drops in the middle of a deploy** and a page does not load, run nothing else: `--rollback` refuses a half-finished install. Keep the output and the newest folder in `/var/backups/vibe4you-production/release-snapshots/`.

## Files
| File | SHA-256 |
|---|---|
| EDITFORM_PAYLOAD_20261224.zip | `@@PAYLOAD_SHA256@@` |
| EDITFORM_DEPLOY.sh | `@@DEPLOY_SHA256@@` |
| EDITFORM_PREFLIGHT_READONLY.sh | `@@PREFLIGHT_SHA256@@` |

How it was made: the scripts are the 23 December trust scripts (themselves the 22 December WATCHIDS scripts) with exact-match edits (new code checks, a check on a backup copy, new post-checks), see `derive_templates.py`. Source commit `@@COMMIT@@`.
