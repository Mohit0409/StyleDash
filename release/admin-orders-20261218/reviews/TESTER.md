# Tester review: V4Y-ADMORD-20261218

**TASK:** Independent test of the admin Orders list release (phases 1 to 3; item 3.6 was investigation only)
**ROLE:** Tester
**BASE COMMIT:** a76c18e
**TESTED COMMIT:** c6b7d8f (release content), package in 42901b7
**FILES CHANGED:** this file only

**Hashes checked (match the files on disk)**
- Payload `cf807e9c716243432fa2f7915623125d9fb7235b67c3c1820fed5289e50f384f`
- ADMORD_DEPLOY.sh `e51951972a118d8089e56ccba2e038db5ac993d02072bdbdb517dd166ebd0246`
- ADMORD_PREFLIGHT_READONLY.sh `0d80a8f8b23aef57ec5e8556b8d7e7c18e30ec6a2cf6fe4b8b14a23adfd5e795`

## RESULT: PASS

Nothing found that changes money or order behaviour, or that should block the release code. Defect 1 means requirement 3.2 is only partly met. Fix defect 2 (runbook) before the owner follows the browser check.

## TESTS
All on synthetic orders in a sandbox on 127.0.0.1. No server was contacted.

- **Package:** payload's five files equal c6b7d8f byte for byte; the four replaced files' baselines equal the rows in the saved live manifest; `check_package.py` 30/30.
- **Node:** 23/23.
- **Python:** 349 tests, 50 not passing; baseline 338, 48 not passing. The only two extra names were 30 s timeouts in `test_surgical_release_integration` under parallel load; that module alone passed 7/7. No new failure.
- **Baseline vs candidate, 19 orders:** every old card button still present (only "Print Label" added); the rupee amounts on each card are the same.
- **Confirmations:** bulk (delivered, confirmed, cancelled; Cancel and Escape), Cancel Order, Cashfree refund, Razorpay refund, external refund, replace, COD collect, cancellation fee, keep order, manual payment, tracking: dismissing wrote nothing. The More-menu dialogs name the order, customer, amount and provider.
- **Bulk confirm:** only the eligible orders were PATCHed; skipped ones were listed. Client transition rules match `update_order_status`.
- **Paging and filters:** 78 orders over 4 pages, no gap or duplicate; each chip count equals its list; date ranges and search (reference, phone with spaces or +91, alternate phone, tracking, product, name) behaved.
- **Layout:** no page overflow at 360, 700, 1000, 1366 px on Orders (cards, list, More open). All 19 sections opened from the menu without errors. Tables on phones still scroll inside their panel.
- **Labels:** PDF pages 50 x 75 mm, one per label, long fields continue on further labels with no clipping; 1002 generated QR codes decoded correctly.
- **Speed (this PC):** 300 orders: old list 9.1 s for 250 rows, new 2.3 s for 25 rows; 1500 orders 3.1 s.

## DEFECTS (none blocking)

**1. Medium: quick filters and Cards/List toggle are not pinned (requirement 3.2).**
Reproduce: Orders, scroll down 4000 px. The search box stays (bottom at 53 px); `.order-chips` and `.order-view` are at about -3200 px.
Where: only `.admin-bar` is sticky (`server/admin/admin.css:143`); `.order-chips` (`:120`) and `.order-view` (`:99`) are inside `#content` (`server/admin/admin.js:2083`). Needs a fix or the owner's acceptance.

**2. Medium (documents): the runbook gives the wrong page size.**
It says 50 per page, "Orders opens with 50 orders", and an old open page shows "the first 50". The default is 25 (`server/admin/admin.js:14`, `scripts/order_list.py:13`); the sandbox showed "Showing 1–25 of 78". An owner following step 1 could think the deploy failed and roll back.
Where: `dist/RUNBOOK.md` lines 13, 76, 77 and the same lines of `templates/RUNBOOK.template.md`. Correcting it changes SHA256SUMS, not the three hashes above.

**3. Low: a late "Select all N matching" answer is applied to a different filter.**
Reproduce: delay the `idsOnly=1` request (I used 9 s), tick "Select all on this page", tap "Select all 58 matching orders", then tap the "To pack" chip. The list shows 8 orders but "58 selected / All 58 matching orders are selected".
Where: `server/admin/admin.js:1975` `selectAllMatchingOrders` does not check `orderRequest`. The bulk confirmation still lists every reference before writing.

**4. Low: bulk cancel does not mention a kept COD booking amount.**
Reproduce: select a COD order with `codAdvancePaid` in packed or out for delivery (fixture SD-FIX-OUTFOR), bulk "cancelled". The dialog says only "Nothing is refunded by this action" and lists references. The single-order dialog does say the booking amount is not returned.
Where: `server/admin/admin.js:1287`.

**5. Low: "Cancel Order" on a paid Cashfree order asks for a reason, then the server refuses.**
The dialog says "Cancelling sends no money back"; on submit the server answers `cashfree_refund_required` (`scripts/termux-admin-server.py:2091`), so nothing changes. The button existed before; the new wording (`server/admin/admin.js:253`) suggests the cancel will go through. Confirmed by reading the code, not by submitting.

## KNOWN RISKS

**What `check_package.py` stands in for, so it is not tested:** root and terminal checks, `flock`, `runuser` readability, file owner and mode (`stat` is faked, `install -o/-g` is removed), systemd stop/start, the fresh backup, and the preflight inside the deploy (run separately, with `systemctl`, `ss`, `df` and the Python version faked). In the deploy flow the post-checks are faked; they are tested separately with `ss` and `systemctl` faked.

**Not verified**
- Python 3.14.4 (tests ran on 3.12; the deploy script compiles and imports the new code on the server before stopping anything).
- Real order data. Orders older than the newest 250 are now rendered for the first time; the deploy's read-only check covers the list rules, not the per-card build of those old records.
- Printing on the Niimbot B1, scanning a printed label, real phones (long-press, `tel:`), Safari.
- "Bill linked" with a really uploaded bill (only the unit tests of the rule and the "No bill" badge in the sandbox).
- The custom date fields while editing only the day of a complete date (the list redraws on each change).

**Behaviour to know:** "To confirm" and the Orders menu badge include unfinished (payment pending) checkouts. Only Orders has a menu badge. An admin page left open from before the deploy lists 25 orders until reloaded.

## MANUAL ACTION REQUIRED
- Owner: accept defect 1 or have it fixed.
- Developer: correct the runbook (defect 2) before deployment.
- Owner, after deploy: the runbook browser check, plus one printed label.

## NEXT ROLE
Manager (release decision, together with `reviews/SECURITY.md`).

---

## Addendum: retest of three fixes and the runbook correction

**BASE COMMIT:** c6b7d8f (tested above) **TESTED COMMIT:** 840eb20, package in 392649d
**Scope:** the change only.

**New hashes (match the files and `dist/SHA256SUMS`)**
- Payload `d08a9b2a023030e40b34cbfb52e31686b2704bcc0bfb2b03878d204980bb8b07`
- ADMORD_DEPLOY.sh `2200f7ca0880f602e9f6ad8112cdfed459675081395034962917c80716738284`
- ADMORD_PREFLIGHT_READONLY.sh `7151e3402ccdb22f0bb32229f8dedc4c6039817c4cee0bd0cd10ef4b934dd312`

### RESULT: PASS

| Defect above | Status | Evidence |
|---|---|---|
| 1. Filters not pinned | Resolved | At 360, 700 and 1366 px the chips and Cards/List stay on screen after scrolling 4000 px. |
| 2. Runbook page size | Resolved | Runbook and template say 25 (50 or 100 selectable); no "50 orders" text left. |
| 3. Late "select all matching" reply | Resolved | Reply delayed 7 s, chip tapped: 0 selected, no banner, nothing ticked. Undelayed select-all still selects all 78. |
| 4. Kept COD booking amount not named | Resolved | Bulk cancel dialog names SD-FIX-OUTFOR; dismissing wrote nothing. |
| 5. Cashfree "Cancel Order" wording (Low) | Unchanged | Not part of this change. |

**Regression checks (360, 700, 1366 px)**
- All 7 chips: list count equals chip count, one set of chips and one view switch on the page, no page overflow.
- Chip toggle off, summary tile, Cards/List (choice still stored), pager, and the jump to a named order all work; the list and the target card land below the pinned bar.
- Keyboard: Tab goes Search, seven chips, Cards, List; Enter and Space work.
- Other sections hide the pinned filters, including when you leave while an orders reload is still loading; they return on Orders.
- No console or page errors; no write requests.

**Tests:** node 24/24; `check_package.py` 30/30; payload's five files equal 840eb20 byte for byte. The Python suite was not rerun: `serve.py` and `order_list.py` have the same hashes as the ones tested above, and no test Python changed. The developer's "349 run, 46 not passing" figure is therefore not re-verified.

**Behaviour to know:** on a phone the chips are one row that is swiped sideways, and the pinned bar is about 104 px tall.

**Limits:** same as "Not verified" above (no real phone, printer, Safari or real order data).

**MANUAL ACTION REQUIRED:** after deploy, the runbook browser check. Use the hashes in this addendum, not the ones at the top.
**NEXT ROLE:** Manager, together with the Security result for these hashes.

---

## Round 3: Delivery Requests page added to the release (2026-12-18)

- **TASK:** test the added customer-facing scope only (redesigned `/delivery-requests`, shipped with the admin release)
- **ROLE:** Tester
- **BASE COMMIT:** `5544360`
- **TESTED COMMIT:** `18d84cb`. HEAD is now `a465617`, which changes only `check_package.py` timeouts and `SECURITY.md`; the package files and hashes are the same.
- **FILES CHANGED by me:** this file only

**Hashes tested**
| File | SHA-256 |
|---|---|
| ADMORD_PAYLOAD_20261218.zip | `d438b1cf67b2deb0497cd2c15721bd1f15c092a52dc41dae006e0a1c87a12920` |
| ADMORD_DEPLOY.sh | `4fba53dc4028706bbcadbdeb8588e24322d92a540f49906c02366c2d66a46c23` |
| ADMORD_PREFLIGHT_READONLY.sh | `66c759ec4ba993b7811b6eec8c164f666255ca4a9c8d209a854a7dad9bef8390` |
| RUNBOOK.md | `bc3d704065425f2856cf1dadd6c926a71197b68a8ed6a5d0c97310deddd3571a` |

### RESULT: PASS, with one behaviour change to decide on (defect 6)

**TESTS** (sandbox on 127.0.0.1, made-up data, no server connection)
- Rebuild into a scratch folder gives byte-identical payload, scripts, runbook and SHA256SUMS.
- The 54 copied live files equal their live-manifest rows. 53 differ from live only by the tag; the 54th is the new page. `server/index.html` differs by one line. No new name already exists in the manifest.
- Page code: payment, COD, cancel, loading of the list and gateway choice are unchanged; only the drawing part was replaced.
- Old against new page, 15 request states, with Cashfree, Razorpay, "payment options loading" and "orders fail to load": quote amounts equal. Pay, COD and Cancel buttons equal except defect 6. COD orders now show COD amounts (the old page showed prepaid ones).
- Pay sends `create-order` / `cashfree` for the right request; COD asks to confirm and dismissing sends nothing; Cancel calls the same address. Track order opens.
- 16 other shop routes show the same content old and new; all 55 new `.js` files import; no old-tag file is loaded; no page overflow at 360, 768, 1440 px; the product-request button stays in the site footer; the new stylesheet is scoped to the page.
- **Real public server** (`termux-spa-server.py`, which equals the live `serve.py`), since the rehearsal uses a stand-in: `/delivery-requests` is the new `index.html` byte for byte, `/` loads the new main file, all 56 added files are served byte for byte. The deploy's shop checks would pass.
- Deploy and rollback order (read, not run): new files go in before `index.html`; rollback restores `index.html` before removing them.
- Not run by me in this round: `check_package.py` (the developer ran it), the Python and node suites (no server or script file changed since `840eb20`).

**DEFECTS**

6. **Medium (narrow case): an unpaid quote whose order was cancelled can no longer be paid from the page.**
   - Scenario: request is `payment_pending`; the linked order is `cancelled` (the admin cancels the unpaid order; the request is not updated), or cancelled and refunded.
   - Old page: Pay button. New page: the card moves to "Past requests" as "Cancelled", with no Pay and no Cancel.
   - The server still accepts paying again with Cashfree (`cashfree_payments.py`, `_quote_local_order`; for an unpaid attempt once Cashfree no longer has it open). Asking again for the same item, quantity and address returns the same stuck request (`termux-spa-server.py`, `active_statuses`), and the admin cannot re-quote a `payment_pending` request.
   - Cause: `requestStatus()` takes the order's `cancelled` over the request's status. Reproduced in the browser; the server side was read, not run.
   - Fix (developer): keep `payment_pending` requests payable, or decide this is intended and say so in the runbook.
7. **Low: redeploying the same package after a rollback can leave some browsers with a broken page.**
   - The public server answers a missing `/assets/` file with 404 and `Cache-Control: public, max-age=31536000, immutable` (seen; server behaviour that exists today).
   - Someone who loaded the new page just before a rollback and then asks for one of the removed files may keep that 404 under the same name (a CDN may too; not checked).
   - Fix: after any rollback, automatic or manual, rebuild with a new tag before deploying again. The runbook asks for new names only when the page changes.
8. **Note, no action needed:** if `/api/orders` fails, a cancelled COD request shows prepaid amounts and finished paid requests stay under active. No payment button appears because of this except as on the old page.

**Unchanged from the old page:** a request whose order is `payment_review_required` still shows Pay (the server refuses a second payment).

**KNOWN RISKS:** the "refunded automatically" sentence (stated in the runbook); real payment windows, real phones, Safari and real data were not tested.

**MANUAL ACTION REQUIRED:** Manager/owner to decide on defect 6 before release; after deploy, the runbook's two browser checks.

**NEXT ROLE:** Manager, together with the Security result for these hashes.

### Round 3 addendum: re-check of the two fixes (2026-12-18)

- **BASE COMMIT:** `18d84cb` · **TESTED COMMIT:** `29bea94` · **FILES CHANGED by me:** this file only

**Hashes tested**
| File | SHA-256 |
|---|---|
| ADMORD_PAYLOAD_20261218.zip | `f673a044f71d3351a37546e17241a60a8e5da55322e9fea9221504aff2a77bac` |
| ADMORD_DEPLOY.sh | `ce211f3e768a70fdb8485b1fd99f5a4717155eba514106702b53ee28a2658e6c` |
| ADMORD_PREFLIGHT_READONLY.sh | `5a0e5077da312123986d42080f7fed02246282a0d417dc267e4a3ffd8cdbf15a` |
| RUNBOOK.md | `8fbc8d19fd8fc5b836d73dcb28936e74f3ca377ea55248768103f3e839f0bb71` |

### RESULT: PASS

- A rebuild is byte-identical to `dist/`.
- Against the previous payload (`d438b1cf`), only `delivery-request-view-v4y-drview-r1.js` changed, plus `RELEASE_MANIFEST.json` and `candidate.sha256`. In the view script, exactly two lines: the status rule and the refund sentence. Deploy and preflight scripts differ only in pinned hashes.
- **Defect 6 is fixed:** both cancelled-order cases stay active with Pay (Cashfree and Razorpay), and Pay sends `create-order` for that request.
- Status rule, previous against new, 154 combinations of request and order status: only `quoted` or `payment_pending` with a `cancelled` order differ.
- 15 states in the browser: only those two cards changed, and the set of Pay, Card, COD and Cancel buttons now matches the old page in every state.
- The new refund sentence shows; "refunded automatically" is no longer in the payload.
- **Defect 7:** the runbook now says to rebuild with new names after any rollback.
- **Not run:** `check_package.py` (the developer is running it), the Python and node suites, and the runbook's new statement that the shop checks the file list at each start.

**MANUAL ACTION REQUIRED:** after deploy, the runbook's two browser checks.
**NEXT ROLE:** Manager, together with the Security result for these hashes and the `check_package.py` result.
