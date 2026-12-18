# Tester: returns rule for orders outside Neemuch (V4Y-OUTPOL-20261219)

- **TASK:** check the release in `release/returns-outside-20261219/`
- **ROLE:** Tester
- **BASE COMMIT:** `3b3d52e`; live base manifest `d7121076`
- **TESTED COMMIT:** `2c365f5`. `check_package.py` has an uncommitted fix by the developer; the package files are not affected.
- **FILES CHANGED by me:** this file only

**Hashes tested**
| File | SHA-256 |
|---|---|
| OUTPOL_PAYLOAD_20261219.zip | `7bd850c72d2e648eab826688537fc86741cd05242edd0656b53dd15bb774408c` |
| OUTPOL_DEPLOY.sh | `d8c8ce497431241450bcedcbeee5b340d83c04524719f3f34678cca6ea06a65d` |
| OUTPOL_PREFLIGHT_READONLY.sh | `aee1c481b4413251a151892287d94bd53d9c3d1c6c746f322102d8128d6896bc` |
| RUNBOOK.md | `60c316b4eed1a2f492c73a110175b98c8631c184615268e7210130ce24e5f80c` |

## RESULT: PASS

**TESTS** (local copies and 127.0.0.1 only, made-up data; no `v4y-outpol-r1` address was requested on vibe4you.in)
- A rebuild is byte-identical to `dist/`.
- The 57 copied live files equal what the 18 December payload (`f673a044`) installed.
- In the payload only the Returns chunk and the Delivery Requests view differ beyond the new tag; `index.html` only loads the new main file.
- Deploy and preflight scripts against the 18 December templates: only names and text, the main script name, and removal of the admin code checks.
- Real public server with the new files: all 56 new files served byte for byte, all new `.js` files import, no old-tag file loads.
- `/returns` shows the new box and first paragraph, with the support number, email, 2 days and 7 days filled in; no overflow at 360 px.
- Delivery Requests, 15 request states: the new line shows on exactly the cards that show payment; buttons are the same as live.
- 13 other routes show the same content as live.
- **Not run by me:** `check_package.py` (developer), the deploy and rollback scripts, real phones, the public site and Cloudflare.

**NOTES for the owner (wording, not blocking)**
1. **Low:** the Returns page still has "Wrong, damaged, defective, or missing item" (report it with photos) below the new box, and the first paragraph does not mark it as Neemuch only. The box accepts only damaged, fake or wrong, with a video. An outside customer with a defective or missing item can read two different rules.
2. The "Cancellation" section also applies to outside customers as written, and the site footer still advertises "2-Day Size Exchange" to everyone.
3. The legal caution and the unchanged effective date are already stated in the runbook.

**KNOWN RISKS:** as in notes 1 and 2.
**MANUAL ACTION REQUIRED:** after deploy, the runbook's browser check.
**NEXT ROLE:** Manager, with the `check_package.py` result. Correcting the runbook's "above the pay details" changes only the RUNBOOK.md hash above.
