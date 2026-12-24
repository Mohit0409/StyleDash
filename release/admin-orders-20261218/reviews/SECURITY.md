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

---

## Round 3: Delivery Requests page added to the release

TASK: review the added scope only (customer page `/delivery-requests` shipped in the same package)
ROLE: Security Agent
BASE COMMIT: 5544360
TESTED COMMIT: 18d84cb (admin files unchanged: still 840eb20; page source 3d8d5ce)

RESULT: PASS. This replaces the hashes above; the earlier packages are superseded.

HASHES (recomputed, match the files and SHA256SUMS)
- ADMORD_PAYLOAD_20261218.zip        d438b1cf67b2deb0497cd2c15721bd1f15c092a52dc41dae006e0a1c87a12920
- ADMORD_DEPLOY.sh                   4fba53dc4028706bbcadbdeb8588e24322d92a540f49906c02366c2d66a46c23
- ADMORD_PREFLIGHT_READONLY.sh       66c759ec4ba993b7811b6eec8c164f666255ca4a9c8d209a854a7dad9bef8390

FILES CHANGED by this review: only this report (not committed).

TESTS
- 54 page files in storefront/live equal their live manifest rows. In the payload, 53 differ from them only by the tag;
  the 54th is the delivery page file. index.html differs only in the main script name.
- The view script and CSS differ from storefront/view only by the tag and the footer-to-div change.
- Payload admin files equal 840eb20. OLD, NEW, unchanged pins and file lists in both scripts match the payload and the
  manifest; the new manifest pin d3964f13... matches a recomputation. Scripts equal the templates outside placeholders.
- Old delivery page file and new view read side by side.
- Two read-only public GETs of vibe4you.in: /delivery-requests equals the manifest index.html byte for byte (so the new
  post-check on that address compares the right thing), CSP allows the new same-origin script and stylesheet, and the new
  view file name answers 404 today.
- Not re-run: the rehearsal (developer reports files+preflight+post 14/14, clean 10/10; other parts were still running).

CHECKED, NO ISSUE FOUND
- Injection and links: all text is rendered through React, no raw HTML. Tracking IDs must match a fixed pattern. DTDC and
  WhatsApp addresses are URL-encoded; the WhatsApp link uses noopener noreferrer.
- Data: the page now also reads the public store list and the signed-in customer's own orders (two existing GET calls).
  Nothing new is sent or stored.
- Pay, cash on delivery and cancel call the same functions. Their conditions are the same or narrower than before. While
  one action runs, every payment and cancel button is now disabled (before: only that card's).
- A paid request whose order waits for stock review is marked "paid" by the server, so no second pay button appears.
- Secrets: the only key-like value in storefront/ is the public Firebase web key, already served by the live shop.
- Deploy: new files go in before index.html switches; rollback restores index.html before removing them, and removes a
  file only if it is byte-identical to the released one. New files take owner and mode from server/index.html.
- The live helper scripts that could be read locally do not load the main file a second time.

FINDING
M1 (Medium, business/customer trust; not a security blocker). storefront/view/delivery-request-view.js, payment block:
   "If money is deducted but the order doesn't confirm, it's refunded automatically." This is not true. No automatic
   refund exists for an order held as payment_review_required (stock could not be confirmed) or for a payment that
   arrives after cancellation: both wait for the owner to refund by hand. Scenario: a customer reads the promise, waits,
   and no money returns until the owner acts. No money or data is at risk from the code, and the runbook tells the owner,
   so the owner may accept it; I recommend removing or rewording the sentence before release, for example
   "If money is deducted but the order doesn't confirm, contact us and we'll refund it."

LOW / NOT VERIFIED
- A power loss between the index.html swap and the manifest write could, if the public service also checks the manifest
  at start, stop the shop as well as the admin at the next restart. Whether it does was not checked. The window is short.
- "Cancel request" still has no confirmation (as before).
- The page was not exercised in a browser by this role. The live v4y-offers-20261214.js was not found locally.

NEXT ROLE: Release owner, who decides M1, once reviews/TESTER.md says PASS for the same hashes.

### Round 3 addendum: two owner-approved fixes (commit 29bea94)

RESULT: PASS. This replaces the Round 3 hashes; the earlier package is superseded.

HASHES (recomputed, match the files and SHA256SUMS)
- ADMORD_PAYLOAD_20261218.zip        f673a044f71d3351a37546e17241a60a8e5da55322e9fea9221504aff2a77bac
- ADMORD_DEPLOY.sh                   ce211f3e768a70fdb8485b1fd99f5a4717155eba514106702b53ee28a2658e6c
- ADMORD_PREFLIGHT_READONLY.sh       5a0e5077da312123986d42080f7fed02246282a0d417dc267e4a3ffd8cdbf15a

CHECKED
- The view script equals its source with the three stated edits (sentence, requestStatus, footer) and the tag. The other
  61 payload files are as reviewed. Deploy and preflight differ from the passed ones only in pinned hashes; the new
  manifest pin d7121076... matches a recomputation.
- M1 RESOLVED: the automatic-refund promise is gone ("contact us and we'll check it and refund you").
- Payability: requestStatus run over every request/order status pair. There is no pair where the new page offers Pay or
  Cancel and the live page would not. A quoted or payment-pending request with a cancelled order now offers Pay, as the
  live page does, through the same call; the server still decides (already paid, held for refund, needs review).
  No new path to double payment or to paying a closed request.
- The runbook now says the shop also checks the file list at start, which covers the unchecked point above.
- check_package.py not run; no browser run by this role.
