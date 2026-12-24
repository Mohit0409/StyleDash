# API before / after samples (single-product and related-products answers only; the product list is unchanged by design)

The samples are the REAL live answers run through the new server function. `sellerDetailsAvailable: true` still shows in the 'after' lines only because the samples come from today's live server, where the seller link is still on; the new server does not send it (the flag defaults to off: tests `test_default_is_off_no_shop_details_leave_the_server` and `test_link_flag_is_off_by_default`).

## casio-mrw-200h-1bv-ea10cf87be27

`GET /api/shop-products/published?slug=...` shop fields:
```
before: {"storeName": "wristoriastore", "storeSlug": "local-shop-855dd498d9cb", "vendorId": "vendor_3d43e92e9da3855dd498d9cb", "badge": "Local Shop", "brand": "Casio", "sellerDetailsAvailable": true}
after : {"storeName": "<absent>", "storeSlug": "<absent>", "vendorId": "<absent>", "badge": "<absent>", "brand": "Casio", "sellerDetailsAvailable": true}
```
tags before: `['local-shop', 'casio mrw-200h-1bv', 'casio', 'wristoriastore', 'unisex', 'accessories']`  after: `['casio mrw-200h-1bv', 'casio', 'unisex', 'accessories', 'watches', 'fashion accessories']`

shortDescription before: `"• 100-meter water resistance\n• Rotating bezel\n• Day and date display at 3 o'clock"`

shortDescription after : `"• 100-meter water resistance\n• Rotating bezel\n• Day and date display at 3 o'clock"`

`GET /api/shop-products/similar?slug=...&limit=8` (8 products): shop fields in 8 before, 0 after. First product before: `{"storeName": "Prime Time", "storeSlug": "local-shop-f73afddb069d", "vendorId": "vendor_cdbcf377d6e3f73afddb069d", "badge": "Local Shop", "brand": "Casio", "sellerDetailsAvailable": true}` after: `{"storeName": "<absent>", "storeSlug": "<absent>", "vendorId": "<absent>", "badge": "<absent>", "brand": "Casio", "sellerDetailsAvailable": true}`

## dhoti-uparna-4147eccee64b

`GET /api/shop-products/published?slug=...` shop fields:
```
before: {"storeName": "Shree Balaji Bhakti Bhandar", "storeSlug": "local-shop-255177537e12", "vendorId": "vendor_f83a9f086145255177537e12", "badge": "Local Shop", "brand": "Shree Balaji Bhakti Bhandar", "sellerDetailsAvailable": true}
after : {"storeName": "<absent>", "storeSlug": "<absent>", "vendorId": "<absent>", "badge": "<absent>", "brand": "", "sellerDetailsAvailable": true}
```
tags before: `['local-shop', 'dhoti uparna', 'shree balaji bhakti bhandar', 'men', 'clothing & fashion', 'mens']`  after: `['dhoti uparna', 'men', 'clothing & fashion', 'mens', 'clothing', 'fashion']`

shortDescription before: `'- High-quality cotton fabric.\n- Attractive red and black embroidery.\n- Beautiful and traditional border design.\n- Suitable for worship and religious c'`

shortDescription after : `'- High-quality cotton fabric.\n- Attractive red and black embroidery.\n- Beautiful and traditional border design.\n- Suitable for worship and religious c'`

`GET /api/shop-products/similar?slug=...&limit=8` (8 products): shop fields in 8 before, 0 after. First product before: `{"storeName": "MEN'S HOUSE", "storeSlug": "local-shop-992f21ec828e", "vendorId": "vendor_73173617e5c0992f21ec828e", "badge": "Local Shop", "brand": "MEN'S HOUSE", "sellerDetailsAvailable": true}` after: `{"storeName": "<absent>", "storeSlug": "<absent>", "vendorId": "<absent>", "badge": "<absent>", "brand": "", "sellerDetailsAvailable": true}`

## casio-mdv-107d-3av-analog-watch-4600810e15b3

`GET /api/shop-products/published?slug=...` shop fields:
```
before: {"storeName": "Prime Time", "storeSlug": "local-shop-f73afddb069d", "vendorId": "vendor_cdbcf377d6e3f73afddb069d", "badge": "Local Shop", "brand": "Casio", "sellerDetailsAvailable": true}
after : {"storeName": "<absent>", "storeSlug": "<absent>", "vendorId": "<absent>", "badge": "<absent>", "brand": "Casio", "sellerDetailsAvailable": true}
```
tags before: `['local-shop', 'casio mdv-107d-3av analog watch', 'casio', 'prime time', 'unisex', 'accessories']`  after: `['casio mdv-107d-3av analog watch', 'casio', 'unisex', 'accessories', 'watches', 'fashion accessories']`

shortDescription before: `'Casio MDV-107D-3AV analog wristwatch. Model MDV-107D-3AV; design as shown in the product image. Offered by Prime Time, Neemuch.'`

shortDescription after : `'Casio MDV-107D-3AV analog wristwatch. Model MDV-107D-3AV; design as shown in the product image.'`

`GET /api/shop-products/similar?slug=...&limit=8` (8 products): shop fields in 8 before, 0 after. First product before: `{"storeName": "Prime Time", "storeSlug": "local-shop-f73afddb069d", "vendorId": "vendor_cdbcf377d6e3f73afddb069d", "badge": "Local Shop", "brand": "Casio", "sellerDetailsAvailable": true}` after: `{"storeName": "<absent>", "storeSlug": "<absent>", "vendorId": "<absent>", "badge": "<absent>", "brand": "Casio", "sellerDetailsAvailable": true}`

