# Reviews of V4Y-EDITORDER-20261224 (2026-12-24), commit 7b3a3f8 + package 9b88aeb

Both reviews were read-only and run by separate agents. Neither found a blocker.

## Security: PASS WITH CONDITIONS
- Route auth, session, CSRF, origin and host checks are the same as the neighbouring address route; unauthenticated call answers 401 (post-check 15).
- Input is validated (exact key set, int line, id strings, reason 3-500 characters); the admin page renders with textContent / escapeText.
- Money, payment, refund, tracking, status never written; shipped / refunded / refund pending / invoiced / cancellation-requested / Try at Home / exchange orders refused; one save under the lock, rolled back on any failure; double submit refused (`line_changed`).
- The private reason is only in the admin-only change history; the customer sees "Product changed by Vibe4You: A to B".
- GST clearing: readers rebuild from the registry or report "verification required"; nothing crashes.
- SHOULD-FIX 1 (accepted, disclosed in the runbook): `billing_audit.py:444` reads the saved tax, so its read-only preview shows 0 output GST for an edited order.
- SHOULD-FIX 2 (accepted): `_reprice_line` keeps the new product's list price in the private pricing row if an old order stored `unitPrice` as a non-integer.
- Deploy package checks: read-only, counts only, no secrets.

## Tester: PASS WITH CONDITIONS
- The 8 tests cover external_cash, outstation, linked delivery request, tracking id and total for the real case (SD-20261220-DA9620). Scratch probes of multi-line quantity 2, orders holding no stock, COD variant swap, Try at Home, stale submit, float price, missing catalogue product, inactive product all behaved correctly.
- get_order, order_page, receipt_pdf, month-end overview and CSV, order documents and billing_audit preview did not crash on a swapped order.
- Condition (operator step, in the runbook): the new watch needs an approved GST class effective on or before the order date (20 Dec 2026), otherwise the order shows "GST Verification Required".
- Nits (accepted): the dialog also lists inactive products and a variant already on another line (the server refuses them); the dialog does not show the new product's list price; no low-stock alert on a swap.
