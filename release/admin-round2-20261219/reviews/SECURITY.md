# Security and release-risk review: V4Y-ADMR2-20261219

TASK: admin Orders round 2 fixes (filter rules, preparing -> packed, admin page, deploy package)
ROLE: Security Agent (independent; did not write the code)
BASE COMMIT: b174327
WORKING/TESTED COMMIT: 2c56e69 (package built from b720571; no scripts/ or server/ difference between the two)
FILES CHANGED: this file only
RESULT: PASS (with the conditions below)
VERDICT: PASS WITH CONDITIONS
NEXT ROLE: Manager

## Exact files reviewed (SHA-256)
| File | SHA-256 |
|---|---|
| ADMR2_PAYLOAD_20261219.zip | `f0c21d95ca9e78757522558ba924ab5632a25219b23eb9bcb4b11e7c3524ffdf` |
| ADMR2_DEPLOY.sh | `5475e470dcd9468c0b0d1e2cceabc708dfd4034d14c392fca79de7abd9e0bd97` |
| ADMR2_PREFLIGHT_READONLY.sh | `b1d35e57371119f56a45b470801fee080e71abbac637dccc07f8acb5ba8db722` |

## Conditions
1. SF-1: fix it (new hashes, re-review of the diff), or the owner accepts it knowingly and checks for cancellation requests and failed refunds by status (placed) until it is fixed.
2. Deploy and roll back only inside tmux and do not press Ctrl+C (SF-2).

MANUAL ACTION REQUIRED: owner decision on SF-1; then the owner's own release phrase and root deploy.

## Findings
No blocker found.

### SF-1 (should fix): a placed order with a pending cancellation or failed refund is no longer counted anywhere that asks for action
`scripts/order_list.py:144-152` (`awaiting_confirmation`).
At base, "To confirm" counted every placed order. Now it leaves out those with `cancellationRequest.status == "requested"` or an unresolved (including `failed`) refund, and no other chip, tile or menu badge picks them up. A customer's cancel request sends the owner no notification (`scripts/termux-spa-server.py:3967`).
Scenario: a customer pays by UPI, asks to cancel the next day. The admin opens Orders: badge 0, "To confirm" 0, no tile for it (only "No supplier bill", or "COD to collect" for COD). The refund is never started unless the card is noticed further down the list. Reproduced with `order_list.select`: paid placed order with a cancel request, and one with a failed refund, both matched only `no_supplier_bill`.
Suggested fix: a "Cancellation / refund to resolve" chip and tile (any open status), or keep these in the badge.

### SF-2 (should fix, inherited from the 18 December template): no rollback if the script is killed by a signal
`dist/ADMR2_DEPLOY.sh:615-645` (`on_exit`, `trap on_exit EXIT`).
When bash is killed by SIGHUP or SIGTERM while a command runs, the EXIT trap sees status 0, so `[ "$status" -ne 0 ]` is false: no rollback, no admin restart, and the lock and `$tmp` are removed.
Scenario: the session drops outside tmux while files are being replaced. Some files are new and the manifest is old; admin stays stopped, and the public service would fail its manifest check at its next start.
Reproduced with a small script on bash 5.3 (Git Bash), not on the server's bash. Adding `trap 'exit 129' HUP; trap 'exit 130' INT; trap 'exit 143' TERM` made the rollback condition true in the same test.
The runbook's tmux step covers the dropped connection and the write window is short, so this does not block. Fix in this package if it is rebuilt anyway, and in the template.

### Minor
- M-1 `server/admin/admin.js:1872-1883`: "Mark Packed" is now the highlighted one-tap step for a preparing order, with no confirmation. It ends the Rs 50 COD booking refund (`scripts/termux-admin-server.py:2100`) and cannot be stepped back. Not a new money effect: base already allowed confirmed -> packed and highlighted "Out for Delivery" from preparing, which ends the refund too. Consider a confirmation for orders with a paid booking amount.
- M-2 `scripts/order_list.py:161-166`: `payment_pending` older than 48 hours is in no chip or tile. This includes a manual order waiting for direct QR verification, and a checkout whose captured payment was never processed. Base listed them in "To confirm". The status filter still finds them. Owner should know.
- M-3 `server/admin/admin.js:1872`: a delivered COD order not yet collected has no "Collect" button in its List row (runbook says so). "COD to collect" still counts it and the card keeps the button.
- M-4 `dist/RUNBOOK.md:91`: for a half-finished install the runbook says to restore by hand but gives no commands.
- Note: `dist/RUNBOOK.md:8` still says no independent review was done.

## Checked
- preparing -> packed: same route, so authentication, CSRF and audit (`order_status` with from/to) are unchanged; guards for pending cancellation, unresolved refund and refunded orders run before it; the status branch touches no inventory or payment field; try-at-home starts only on delivered. Other users of `packed` (COD booking forfeit, refund refusal, invoice eligibility, tracking, address change/replace, customer cancel) already handled it, since confirmed -> packed existed.
- Buttons and filters for wrong-money paths: server gates unchanged; refund amounts are now shown exactly, not rounded. None found that ships an unpaid prepaid order or changes a refunded amount.
- New markup: stored values go through `escapeText`; labels are fixed text; `rupeesText` gets numbers on button paths.
- Malformed records (non-list history, wrong types): list rules did not fail. A year-9999 UTC timestamp raises OverflowError in the date conversion (contrived; base did the same for `createdAt`).
- Deploy script against the 18 December template: differences are names, removed shop steps and the added count lines. Read through: payload and preflight copied before hashing, root-owned package location, pinned manifest and files, empty `ADDED` under `set -u` (fine on bash 4.4+), snapshot verified, atomic replace keeps owner/group/mode from the snapshot (a 640 .py becomes 644), service-account read test before restart, rollback refuses a later or half install. New output prints counts only.
- Preflight: read commands only.
- Package: rebuilding from the builder into a scratch folder gave byte-identical dist files; payload code equals 2c56e69; `bash -n` passes on both scripts.
- Secret scan (patterns for payment keys, private keys, cloud/Git tokens, quoted passwords/secrets) of the diff (base manifest excluded) and payload members: no hits.

## TESTS
- `unittest server.tests.test_order_list server.tests.test_admin`: 53 run, 3 failures, 1 error. The same four fail at b174327 (47 run), so none is from this change.
- `node server/tests/test_admin_orders_ui.cjs`: 25 passed, 0 failed.

## NOT checked / KNOWN RISKS
- No server, live site or production data; live files are trusted to equal the pinned manifest.
- `check_package.py` rehearsal (another reviewer runs it), full test suite, frontend npm commands.
- No browser or phone check of the page or CSS.
- Scripts not run on Linux; backup, self-heal and `run-admin.sh` behaviour on the host not inspected.
- Unchanged parts of the deploy template (data guard, backup checks) were not re-audited line by line beyond reading them once.
