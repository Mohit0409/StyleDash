# Tester re-check: admin Orders round 2 (V4Y-ADMR2-20261219), HEAD 3b833f7

Scope: `git diff 2c56e69 HEAD` only. Read-only; no edits, no server access. Reviewer did not write this code.

## Verdict: PASS WITH CONDITIONS for HEAD 3b833f7

All three earlier findings are fixed and verified. No blocker. Conditions are small and none needs a rebuild unless the owner wants the optional hardening.

## What I ran
- `python -m unittest server.tests.test_order_list`: **17 tests OK**.
- `node --test test_admin_orders_ui.cjs test_bulk_csv_ui.cjs`: **30 pass, 0 fail**.
- `cd dist && sha256sum -c SHA256SUMS`: all 4 files OK (payload zip, ADMR2_DEPLOY.sh, ADMR2_PREFLIGHT_READONLY.sh, RUNBOOK.md).
- Unzipped the payload (read-only, in scratchpad): admin.css, admin.js, index.html and order_list.py are byte-identical (sha256) to `git show 3af3d4a:<path>` (and to HEAD, since HEAD only changed release files). serve.py hash equals the manifest and candidate.sha256 (source `scripts/termux-admin-server.py` is untouched in the diff). `candidate.sha256` lists the same five hashes as RELEASE_MANIFEST.json. `source_commit` is 3af3d4a.
- dist/ADMR2_DEPLOY.sh contains `trap 'exit 129' HUP`, `exit 130` INT, `exit 143` TERM (lines 649-651, after `trap on_exit EXIT`) and `cancel_refund={counts['cancel_refund']}` in the ADMR2_COUNTS line (line 512).
- `python check_package.py failures` (re-run, with git safe.directory passed through GIT_CONFIG_* env vars, no global config change): **6/6 PASS**, including HUP, TERM and INT mid-deploy rolled back with the admin started again. (Your 35/35 total is not re-run; only this part.)
- Ad-hoc adversarial probe of `needs_resolution` (see below).

## Findings (ranked)

1. **Low / owner decision: open cancellation request on a cancelled order is not in the chip.** The rule excludes it (test `CANCELLED-ASKED` asserts this). But `admin.js` `requestOnCardFace` says "an open one always stays on the card with its buttons" even when the order is cancelled, and the fee-collect button is shown for any request still `requested`. So if such a state exists in live data, the card shows an open request that no chip counts. Likely rare (cancelling normally closes the request); the earlier finding did not cover it. Optional: check live data for `status=cancelled` with `cancellationRequest.status=requested` after deploy, or drop the exclusion.
2. **Low: dangling reference in RUNBOOK.** dist/RUNBOOK.md says the re-check "is recorded in `reviews/RECHECK.md`". The file is `reviews/TESTER_RECHECK.md` (and there is no Security re-check yet). Fix the wording in templates/RUNBOOK.template.md; this needs a rebuild of the package and a new SHA256SUMS, so batch it with any other change. The runbook also says both reviews "passed": true for the first build; make sure this is not read as covering HEAD before the Security re-check exists.
3. **Low / advisory hardening: a second signal during rollback.** The new traps stay active inside `on_exit`. A second HUP/TERM/INT arriving while the rollback is running executes `exit 1xx` inside the EXIT trap and abandons the rollback half-done. This is no worse than before (default disposition also killed the shell), so not a regression. A `trap '' HUP INT TERM` at the top of `on_exit` would close it.
4. **Info: placed orders in neither "To confirm" nor "Cancel / refund".** Brute-forced status=placed across paymentStatus and method. Every `paid` order is in exactly one of the two lists (the gap from the earlier finding is closed). Orders in neither: unpaid COD with an unpaid booking amount, `pending` non-COD, `failed`, and placed orders whose paymentStatus is `refunded`, `partially_refunded`, `transferred` or empty, when they have no open refund/cancel request. These are not "paid and waiting for confirmation", so I consider them correct; mentioned only for completeness.

## Answers to the check list
- (a) Tests pass as stated.
- (b) Malformed values are safe: a string, list or None as cancellationRequest/refundRequest, a list or None as `status`, and `FAILED` in upper case all return False without raising (strict dict and exact-string checks, same as the card's confirm-button rule in admin.js line 1877 and the server's tracking check). Test orders are excluded (quick_match returns False first, counts skip them). Cancelled orders: open cancel request excluded (finding 1); failed/uncertain/submitting refund on a cancelled order is included. To confirm and Cancel / refund are mutually exclusive by construction (awaiting_confirmation calls needs_resolution). count == list: both come from the same `hits` in one pass; test asserts equality.
- (c) `orderPaidMarkup` returns '' for `paymentMethod==='cod'` and for `externalPayment`; the online-paid path is unchanged, and the existing assertions (later payment shows a Paid line, same minute / earlier order / pending / no timestamp show none) still pass. A COD order whose prepaid online payment is later is intentionally hidden too, per the stated rule.
- (d) Package verified as above.
- (f) Nothing else wrong in the diff. CSS: 8 tiles at desktop, 4 under 1150px, 3 under 900px (first tile spans all, so 8 tiles = 1 + 7 gives rows of 1, 3, 3, 1: acceptable, not checked in a browser). Asset version r3 is in both index.html links, so caches refresh. QUICK_FILTERS order change only affects ADMR2_ORDERS_CHECK iteration.

Not done: no browser check, no run against real orders (needs the deploy's ADMR2_COUNTS on the server).
