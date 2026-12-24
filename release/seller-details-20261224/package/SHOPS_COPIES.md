# styledash_shops.py: public copy vs admin copy (both live today, after the trust release)

The public server (`/opt/vibe4you-production/server/styledash_shops.py`, 4074 lines) is an OLDER, smaller copy than the admin server's (`admin/styledash_shops.py`, 4547 lines). The admin copy has 23 extra hunks, all admin-only features: reopening a rejected vendor, the `admin_removed_shop_products` table, shop GST label (set / preview / apply), bulk commission, bulk feature/manage products, paginated admin product lists, GST status fields in the shop serializer. None of them touches seller details, `_seller_link_enabled`, `get_seller_details` or the public product output. The diff between the two live copies is in `package/SHOPS_COPIES.diff`.

This release does NOT replace either file. It applies ONE hunk (the same hunk) to the live bytes of each, with the exact-context applier in `package/make_candidate.py` (every context line must match once; line endings kept). The proof that nothing else changed is the two diffs below, live file -> candidate file.

## Public copy: live -> candidate
```diff
--- live server/styledash_shops.py
+++ candidate
@@ -3639,5 +3639,6 @@
     def _seller_link_enabled() -> bool:
-        """Owner setting SELLER_DETAILS_LINK (on).  Set STYLEDASH_SELLER_DETAILS_LINK=off to switch it off."""
+        """Owner setting SELLER_DETAILS_LINK: OFF (the owner removed shop details from product pages).  Only an explicit
+        STYLEDASH_SELLER_DETAILS_LINK=on brings the link and the seller route back."""
         import os
-        return os.environ.get("STYLEDASH_SELLER_DETAILS_LINK", "on").strip().casefold() != "off"
+        return os.environ.get("STYLEDASH_SELLER_DETAILS_LINK", "off").strip().casefold() == "on"
 
```

## Admin copy: live -> candidate
```diff
--- live admin/styledash_shops.py
+++ candidate
@@ -4116,5 +4116,6 @@
     def _seller_link_enabled() -> bool:
-        """Owner setting SELLER_DETAILS_LINK (on).  Set STYLEDASH_SELLER_DETAILS_LINK=off to switch it off."""
+        """Owner setting SELLER_DETAILS_LINK: OFF (the owner removed shop details from product pages).  Only an explicit
+        STYLEDASH_SELLER_DETAILS_LINK=on brings the link and the seller route back."""
         import os
-        return os.environ.get("STYLEDASH_SELLER_DETAILS_LINK", "on").strip().casefold() != "off"
+        return os.environ.get("STYLEDASH_SELLER_DETAILS_LINK", "off").strip().casefold() == "on"
 
```
