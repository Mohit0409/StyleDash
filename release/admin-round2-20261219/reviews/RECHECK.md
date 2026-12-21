# Re-check of the review fixes (HEAD 3b833f7, payload e82da3ea0b3d401cfd97145c5f9e6b60e923306d0ed5c83cc7043181dcbd7213)

Scope: only the diff 2c56e69..3b833f7, which fixes the findings of reviews/TESTER.md and reviews/SECURITY.md.
Full reports: reviews/SECURITY_RECHECK.md and reviews/TESTER_RECHECK.md. Both reviewers were separate agents that did not write the code.

| Role | Verdict |
|---|---|
| Security | PASS. SF-1 (cancellation / failed refund hidden from every list) and SF-2 (no rollback on a dropped connection) are closed. |
| Tester | PASS WITH CONDITIONS (all low, no blocker). The three earlier findings are fixed. |

Open, accepted for this release:
1. A cancelled order whose cancellation request is still marked "requested" is not in the Cancel / refund chip, but its card still shows the request. Look at it after deploy; the chip counts only open requests on orders that are not yet cancelled.
2. A second signal sent while the rollback is already running can stop that rollback half way. This was true before this build; it is not a regression. Optional hardening later: `trap '' HUP INT TERM` as the first line of `on_exit` (changes the deploy script hash).
3. Minor findings 3 to 6 of the first Tester report and the minor findings of the first Security report are unchanged (two green buttons on COD cards, taller pinned bar on a sideways phone, edge cases with very old orders and very long words on labels).

Checked by the reviewers: test_order_list 17 and Node 30 pass; the 35 rehearsal checks pass (the Tester re-ran the failure part, 6/6, including HUP, TERM and INT rollbacks); every paid placed order is in exactly one of To confirm and Cancel / refund; chip count equals its list; the payload holds only the five admin files and the manifest and equals the committed files at 3af3d4a; ADMR2_COUNTS prints counts only; no secrets in the diff.
