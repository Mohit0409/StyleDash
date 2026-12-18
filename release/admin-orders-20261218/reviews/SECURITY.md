TASK: Security review of V4Y-ADMORD-20261218 (admin Orders list improvements)
ROLE: Security Agent (independent of the developer)
BASE COMMIT: a76c18e (live admin files)
TESTED COMMIT: release content c6b7d8f; package 42901b7

HASHES REVIEWED (recomputed, all match the files and SHA256SUMS)
- ADMORD_PAYLOAD_20261218.zip        cf807e9c716243432fa2f7915623125d9fb7235b67c3c1820fed5289e50f384f
- ADMORD_DEPLOY.sh                   e51951972a118d8089e56ccba2e038db5ac993d02072bdbdb517dd166ebd0246
- ADMORD_PREFLIGHT_READONLY.sh       0d80a8f8b23aef57ec5e8556b8d7e7c18e30ec6a2cf6fe4b8b14a23adfd5e795

FILES CHANGED: only this report.

RESULT: PASS
No finding blocks release. The findings below are all Low.

TESTS (local sandbox only, synthetic data, no server contacted)
- Payload members are byte-identical to c6b7d8f. The "old" pins equal a76c18e and the rows of base/live-manifest.sha256.
- EXPECTED_NEW_MANIFEST recomputed from the base manifest and the payload: 95227fff... matches.
- check_package.py: 30/30 PASS. server.tests.test_order_list: 11 tests OK.
- Deploy and preflight scripts read in full; deploy diffed against base/MONTHCA_DEPLOY.sh.
- Browser (Chromium) with hostile markup in name, phones, address, pincode, product fields, tracking ID, timeline,
  cancellation reason, replacement links, history entries and dates: cards, History, list view, bulk dialog, labels and
  search showed 0 injected elements and no script ran.
- Orders API without a session: 401 (list, idsOnly, pageSize=100). Status PATCH without CSRF token: 403.
  Malformed or oversized query values: 200.
- Server timing of one list request with synthetic orders: 300: 1.2 s; 2,000: 2.3 s; 8,000: 6.1 s.
- git status clean after testing.

CHECKED, NO ISSUE FOUND
- Scripts: payload and preflight are copied to a root-only folder and verified there before use; the approval phrase is
  read from the terminal only; a failure after the first write rolls back; data guard and orders check print counts,
  table names and error types only, never order contents.
- The server diff changes only the order list read (GET /api/admin/orders). No new route and no new write route.
  Payment, refund, cancellation, COD, GST, total and tracking code is unchanged. No database or data file is newly written.
- Bulk cancel is stricter than before. The "all matching" records carry every field the eligibility rules read.
- QR encoder: input is limited to 20 characters of a fixed alphabet, otherwise no QR. No CSV output added. The only new
  links are tel: links built from digits.
- No secrets in the diff or package (the only password is the existing test fixture's).

FINDINGS (Low, not blocking)
L1. "Select all matching" can apply a stale selection. server/admin/admin.js:1975 (selectAllMatchingOrders) has no
    request-order check. Reproduced: click "Select all 82 matching", tap the "To pack" chip before the reply; the new
    10-order view then says "All 82 matching orders are selected". "Apply once" acts on the old 82. The confirmation lists
    every reference and the server still validates each change, so a change needs the owner to confirm. New in this change.
L2. Search text reaches the admin service log more often. Search-as-you-type sends ?q=<name or phone> on every 300 ms
    pause, and log_message (scripts/termux-admin-server.py:3284) logs the full request line. Scenario: customer names and
    phone numbers collect in the service journal. Logging of ?q= on the Search button existed before; the frequency is new.
L3. Every list request computes GST for every customer order (scripts/order_list.py:187, called from
    termux-admin-server.py:694), including pages, idsOnly and each search pause; before, at most 250. Scenario: with
    thousands of orders the page takes several seconds and overlapping searches queue in the admin process. The timing
    above had no invoice database, so production may be slower. Checkout is not held during the GST work: the shared lock
    covers only two file re-reads (before: one, termux-admin-server.py:703 adds the second).
L4. scripts/order_list.py:71: a stored createdAt at the very edge of the calendar (e.g. year 9999 with an offset) raises
    OverflowError and the whole list answers 500. createdAt is set by the server, not by customers, and the deploy's
    orders check reads every current order first, so this is robustness only. New in this change.

EXISTING BEFORE THIS CHANGE (same design as the earlier release scripts)
P1. If the server loses power mid-swap, the admin service refuses to start (manifest mismatch) and --rollback also
    refuses, because it requires every file to be the new one. Recovery is by hand from the snapshot; the runbook does not
    describe it. The shop keeps running.
P2. An SSH disconnect during the deploy depends on the script's exit trap. Running it inside tmux would remove the risk.
P3. The import check runs as root and loads live modules. They are verified against the pinned manifest, but a file not
    listed in the manifest (for example a stale __pycache__ entry) is not checked. This depends on who can write
    /opt/vibe4you-production, which was not verified.
P4. Bulk "cancelled" allows a packed or out-for-delivery COD order whose booking amount was paid, without refunding it
    (the same rule as before; the dialog says nothing is refunded).

KNOWN RISKS / NOT VERIFIED
- Nothing ran on production or a Linux VM. The rehearsal replaces systemctl, flock, runuser, stat, the backup run and
  the terminal prompt with stand-ins.
- Real file ownership and permissions, Python 3.14.4 behaviour, and real order data were not tested.
- Printing on the Niimbot B1, scanning the QR code, and browsers other than Chromium were not tested.
- The runbook reports a failed backup on 18 December; the deploy stops at its backup step until a backup succeeds.

MANUAL ACTION
- Owner: get one successful backup, compare the three hashes above on the server, run the preflight, then deploy.
- Owner: before a bulk "Apply once", read the list in the confirmation (L1).

NEXT ROLE: Release owner, once reviews/TESTER.md also says PASS for the same hashes. L1 to L4 can go in a follow-up.

---

## Addendum: re-review

SCOPE: only the change c6b7d8f..840eb20 (69271eb, 8932bf2, 840eb20) and the rebuilt package (commit 392649d).

RESULT: PASS. This replaces the hashes above; the earlier package is superseded.

NEW HASHES (recomputed, match the files and SHA256SUMS)
- ADMORD_PAYLOAD_20261218.zip        d08a9b2a023030e40b34cbfb52e31686b2704bcc0bfb2b03878d204980bb8b07
- ADMORD_DEPLOY.sh                   2200f7ca0880f602e9f6ad8112cdfed459675081395034962917c80716738284
- ADMORD_PREFLIGHT_READONLY.sh       7151e3402ccdb22f0bb32229f8dedc4c6039817c4cee0bd0cd10ef4b934dd312

CHECKED
- Payload files are byte-identical to 840eb20. Only admin.js, admin.css and index.html differ from c6b7d8f.
- Deploy and preflight: putting the earlier pinned hashes back into the new scripts gives exactly the scripts passed
  above (e51951..., 0d80a8...), so only pins changed. The pinned new manifest 6a0d069b... matches a recomputation.
- check_package.py: 30/30 PASS.
- L1 RESOLVED. With the reply delayed, changing a quick filter or typing in search left nothing selected; without a
  change, "Select all matching" still selects all 82.
- Bulk cancel names the order whose paid COD booking amount is kept (text only, inserted as text). Which orders are
  sent is unchanged.
- Pinned filters and view switch: escaped markup, a click handler that only reaches the two existing read-only actions,
  cleared outside Orders. No write request added. In Chromium: no CSP violation, no page error, no injected element.
- Runbook: now states 25 orders per page and describes recovery from a half-finished deploy (P1) and tmux (P2).

STILL OPEN (unchanged, not blocking): L2, L3, L4, P3, and P4 (now stated in the confirmation).
NOT VERIFIED: as above; the new pinned bar was not checked for layout or in browsers other than Chromium.
The "before a bulk Apply once" note under MANUAL ACTION is no longer needed for L1.
