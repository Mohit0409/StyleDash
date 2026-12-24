# Watch visibility, Phase 1 (2026-12-22): built offline, NOT deployed, NOT committed

Branch `watch-visibility-phase1-20261222`, worktree `.worktrees/watch-visibility-20261222`, from commit e2593e3.

## Base: UNVERIFIED against the live server
The six code files match the 19 Dec live manifest (2d63885b) byte for byte: termux-spa-server.py, termux-admin-server.py,
styledash_shops.py, seo_catalog.py, watch_merchant_fields.py, watch_seo_titles.py. The two data files copied into scripts/
(watch_seo_titles.json, merchant_field_edits.json) also match it. Not checked: the 21 Dec release (live manifest c7608aab)
and anything changed since. Server reads were blocked, so the owner must compare hashes before deploy.
Proof the base is right for the feed: rebuilding the feed offline from the public product list gave 4336 items, the same
ids as the live feed (0 only-live, 0 only-rebuilt).

## What changed
1. gtin / mpn: nullable columns (migration 13, additive, reversible), admin-only setter `/api/admin/shop-products/<id>/identifiers`,
   Admin "Barcode / model" button, public API shows them only when set, feed `g:gtin`/`g:mpn`, JSON-LD gtin8/12/13/14 + mpn.
   Stored mpn is sent (admin typed it); a code guessed from the name is still held back (MPN_PUBLISHED stays False).
2. Titles: watch size/colour placeholders ("Default", "One Size", "As shown", "M", ...) dropped from feed titles (watches only);
   92 new reviewed titles added to watch_seo_titles.json (43 existing kept, 135 total), each guarded by name, brand, description hash and colours.
3. Price: no change needed. All 7 watches named in the brief now show the same price on the page, in JSON-LD and in the feed.
4. Delivery/stock: preview only. No stock mismatches. 50 watch listings are local-only. NOT enabled: 2065 of 2725 products are local-only,
   so removing them from the feed would remove about 76% of it. Needs mj's decision.

## Evidence
- server/tests/test_product_identifiers.py: 14/14 (validators, migration, setter, public output, feed builder).
- test_shop_workflow, test_catalog_normalization, test_published_product_catalogue_limit: same 8 failures + 1 error on the unmodified base.
- test_admin, test_release_blockers, test_surgical_combined_release: same 3 failures on base and branch.
- reports/: mpn-dry-run.csv (135 ready of 138), titles-before-after.csv, feed-before-after.csv (163 watch titles change, 0 others), preview-*.csv.
- Rebuilt feed: watch titles with a placeholder word or bracket 108 -> 0.

## Not done / needs mj
- No independent Tester/Security review, no server rehearsal, no Merchant Center test fetch, no deploy package.
- Do not fill mpn values from mpn-dry-run.csv until mj accepts that seller-typed codes count as evidence (owner decision 20 Nov).
- Task 4 scope (above), and whether non-watch products need the same title rule.
- Deploy: admin.js/serve files need the usual hash-gated package; migration 13 needs a DB backup first.

## Deploy package (revision 4, built 2026-12-23): `package/dist/`
Start with `package/dist/RUNBOOK.md`; what was and was not rehearsed: `package/REHEARSAL.md`.
Pinned on the live manifest after the 21 Dec admin release (`c7608aab4be9...`, rebuilt offline; hash equals the one recorded then).
Revision 4: payload `7aeae3f4...`, preflight `a7f826de...`, new manifest `60fdd77e...`, deploy `a211924b...`, runbook `1410c755...`. Source commit `638e9f6`.
8 files replaced, both services restart, two nullable columns added (tried first on a copy of the fresh backup).
Rehearsed offline end to end with stand-ins (52/52, `package/REHEARSAL.md`). Reviewed once offline on revision 3 (Tester PASS WITH CONDITIONS, Security PASS); revision 4 fixes their findings and has NOT had a second review. NOT run on the server.
Revision 2 (2026-12-23, after my own review): the deploy script now starts the tunnel explicitly after every public restart (as the 16 Dec manual-link r3 did), waits for it to stay active (post-check 12), and the rollback verification requires it. Revision 3 (2026-12-23, second own review): a redeploy after a rollback was refused because the check on the backup copy demanded that the columns be absent; it now accepts existing columns and saved values and requires them unchanged. Open nit left as is: seller-facing product lists show `gtin`/`mpn` as null (`_serialize_product` hard-codes admin=True).
Revision 5 (2026-12-23, first real server run): preflight passed 52/0, then the deploy stopped itself at the test on the backup copy (admin role: `Invalid product category`, caused by 4 live Toys & Games products and the older category rules of the admin code; the test called the public product listing from the admin code, which the live admin never does). Nothing live changed. Fixed in the deploy script only (payload unchanged); harness gained a regression case that reproduced the failure before the fix.
Revision 4 (2026-12-23, after the Tester and Security reviews): the Google feed sends `g:gtin`/`g:mpn` only for a product with ONE variant (the feed has one item per variant, so one saved barcode would have sat on every colour; 8 live watches have several); an all-zero barcode and placeholder model numbers (N/A, None, Default, Unknown, TBD, only zeros) are refused when saved and ignored when published; `syntax_check_candidate` now fails on the FIRST compile error (it used to be masked by the second command under `|| die`); runbook gained the rollback-PASS and stale-lock notes. Still open: `is_watch_listing` is a loose word match ("Watch Strap" counts, "Wristwatch" does not), feed titles only.
