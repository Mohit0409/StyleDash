# Tester report: admin Orders round 2 fixes (V4Y-ADMR2-20261219)

## Verdict: PASS for commit 2c56e69

No blocker. Two "should fix" display faults in the new "Paid" line (requirement 7), and minor points below.
The Manager can accept them for this release or return them to the Developer. Any code fix changes all three
hashes and needs the package rebuilt and the change retested.

Hashes this verdict covers:

| File | SHA-256 |
|---|---|
| ADMR2_PAYLOAD_20261219.zip | `f0c21d95ca9e78757522558ba924ab5632a25219b23eb9bcb4b11e7c3524ffdf` |
| ADMR2_DEPLOY.sh | `5475e470dcd9468c0b0d1e2cceabc708dfd4034d14c392fca79de7abd9e0bd97` |
| ADMR2_PREFLIGHT_READONLY.sh | `b1d35e57371119f56a45b470801fee080e71abbac637dccc07f8acb5ba8db722` |

## Handoff

- TASK: independent test of admin Orders round 2 fixes and the deploy package
- ROLE: Tester
- BASE COMMIT: b174327
- WORKING/TESTED COMMIT: 2c56e69
- FILES CHANGED: none by the Tester, except this report
- TESTS: see "What was run"
- RESULT: PASS
- KNOWN RISKS: findings 1 to 6; nothing was run against production or a Linux VM
- MANUAL ACTION REQUIRED: owner's browser check in RUNBOOK.md after deploy; RUNBOOK "No independent Tester or
  Security review" line is out of date once both reviews are in
- NEXT ROLE: Manager

## Findings

### 1. Should fix: a COD order with a Rs 50 booking shows the booking time as "Paid"
`server/admin/admin.js:218` uses `paymentVerifiedAt`, which on a COD booking order is the Rs 50 booking time.
Once the balance is collected the status is `paid`, so the line appears.
Reproduce: COD order, `codAdvanceAmount` 50, `codAdvancePaid` true, `paymentVerifiedAt` 4 minutes after creation,
`paymentCollectedAt` 2 days later, `paymentStatus` paid. The heading reads "Paid 11:54 am" (the booking); the
Payment panel reads "Cash" with the real collection time.

### 2. Should fix: a payment recorded outside the website shows the verification time as "Paid"
Same line. For `external_*` orders `paymentVerifiedAt` is when the administrator verified the bank credit, not
when money was paid.
Reproduce: `externalPayment.paymentDate` 3 days ago, `paymentVerifiedAt` now. The heading says "Paid <today, time>";
the bottom of the same card says "External upi · Paid <3 days ago>".

### 3. Minor: COD cards still have two green buttons, including delivered and blocked orders
`server/admin/admin.js:1886-1899` demotes only the other status buttons. "Collect Rs ... COD Balance"
(line 2152) stays green beside the primary step. Delivered and cancellation-requested COD orders have no primary
action (correct) but still show a green Collect button.

### 4. Minor: the pinned bar is taller on tablets and landscape phones
`server/admin/admin.css:146-151`: chips now wrap, and fold only at 500px or less. Pinned bar height, base to new:
667x375 and 740x360: 104 to 168px (47% of a 360px-high screen); 700px wide: 104 to 168px; 501px: 203px;
360px with "Filters" open: 246px; 320px: 316px. All chips stayed reachable.

### 5. Minor: an old order without a "placed" history entry can count as today's order
`scripts/order_list.py:86-102`: the earliest recorded placed-or-later entry wins even when `createdAt` is much older.
Reproduce: `createdAt` 1 November, history only `preparing` at today's time: counted in "Today's orders". The same
happens with the "cancellation request was withdrawn/not accepted" notes, which `REPEAT_NOTES` (line 24) does not
list. Orders created by the current code always have the entry.

### 6. Minor, existing code (not in this diff): one unbroken token longer than a label is cut off
`server/admin/admin.js:1969-1971`. A synthetic 700-character street with no spaces clipped on label 2 of 3
(153px hidden). Ordinary long addresses (about 900 characters with spaces) printed complete over 4 labels.

## Requirements

| # | Result | Evidence |
|---|---|---|
| 1 To confirm | met | chip = tile = badge = list (35); only confirmable orders |
| 2 Awaiting payment | met | 47h in, 49h out, undated out; exact 48h in the unit test |
| 3 Payment review | met | chip and tile 2 = list, includes a 30-day-old order |
| 4 COD / GST exclusions | met | unit tests and list check; diff changes no money or GST calculation |
| 5 Today's orders | met | tile 36 opened a list of 36; finding 5 |
| 6 Waiting line / cancelled | met | card text checked for pending, review (with and without a time), 2 cancelled orders |
| 7 Times | met with findings 1, 2 | heading and Placed step agree |
| 8 Packed and primary action | met; finding 3 | Cards and List matched on all 55 rows; single and bulk Preparing to Packed worked in the browser |
| 9 Chips reachable | met; finding 4 | 320, 360, 390, 500, 501, 700, 999, 1000, 1280px, both views, no page side-scroll |
| 10 Refunds, dialogs, labels | met; finding 6 | "649.50" shown; Escape and Cancel on every order dialog and the bulk dialog sent nothing |

## What was run

- Python `unittest discover -s server/tests`: base 349 tests, 26 failures, 24 errors, 4 skipped; new 355 tests,
  26 failures, 24 errors, 4 skipped. The two failing lists are identical: no regression, 6 new tests pass.
- `node --test server/tests/*.cjs`: base 24/24, new 29/29.
- `check_package.py`: `files preflight post` 12/12, `clean` 10/10, `failures refused` 10/10.
- `build_package.py` in a scratch copy: all 5 dist files byte-identical. `sha256sum -c SHA256SUMS`: all OK.
- The 5 admin files in the payload equal the files committed at 2c56e69.
- RUNBOOK commands and claims read against the deploy and preflight scripts: no mismatch found.
- Playwright on a throwaway local admin with the Tester's own synthetic orders (including script-injection text:
  nothing executed).
- `git diff --check` on the code, tests and templates: clean.

## Not tested

- Anything on the server: no SSH, no production data, no real counts, no backup, systemd or file ownership.
- No Linux or VM rehearsal; `check_package.py` replaces root and systemd steps with stand-ins.
- Real phones, real browsers other than Playwright Chromium, and physical label printing.
- GST-missing counts with a real GST book (the sandbox had none to count).
- Razorpay and Cashfree calls; the shop (public) site, which this release does not change.
- Frontend typecheck, lint, vitest and build: no `src/` file changed.
- Security review: separate role.
