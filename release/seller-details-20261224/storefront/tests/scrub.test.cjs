// The display scrub (scrub_block.js) on real live descriptions.  node scrub.test.cjs
const fs = require("fs"), path = require("path"), https = require("https");
const src = fs.readFileSync(path.join(__dirname, "../scrub_block.js"), "utf8");
const fn = new Function(src + "; return __v4yNoShop;")();
let bad = 0, n = 0;
const eq = (got, want, label) => { n++; if (got !== want) { bad++; console.log("FAIL", label, "\n  got :", JSON.stringify(got), "\n  want:", JSON.stringify(want)); } else console.log("PASS", label); };
const P = (name) => ({ storeName: name });
eq(fn("Casio MDV-107D-3AV analog wristwatch. Model MDV-107D-3AV; design as shown in the product image. Offered by Prime Time, Neemuch.", P("Prime Time")), "Casio MDV-107D-3AV analog wristwatch. Model MDV-107D-3AV; design as shown in the product image.", "Offered by <shop>, Neemuch.");
eq(fn("Slim, lightweight design. Sold by Prime Time, Neemuch. MRP \u20b91,595.", P("Prime Time")), "Slim, lightweight design. MRP \u20b91,595.", "Sold by <shop>, Neemuch. MRP");
eq(fn("Timex wrist watch from Prime Time, Neemuch.", P("Prime Time")), "Timex wrist watch.", "wrist watch from <shop>, Neemuch");
eq(fn("MRP \u20b96,895. Prime Time offer 10% off on this watch.", P("Prime Time")), "MRP \u20b96,895. Offer 10% off on this watch.", "<shop> offer 10% off");
eq(fn("Shop for Joy Sunscreen Lotion at Apex Pet Mart on Vibe4You.", P("Apex Pet Mart")), "Shop for Joy Sunscreen Lotion on Vibe4You.", "Shop for X at <shop> on Vibe4You");
eq(fn("Balm or related item from Jain Pharma invoice A001060. Check packaging.", P("Jain pharma")), "Balm or related item. Check packaging.", "from <shop> invoice A001060");
eq(fn("Kashmiri watch\nBulk qty contact 9999900000", P("Uphaar Basket")), "Kashmiri watch", "bulk qty contact + phone");
eq(fn("Call +91 98765 43210 now", P("X")), "now", "phone alone (cue and digits cut)");
eq(fn("BAGS N MORE ( LAVIE) sling bag", P("BAGS N MORE ( LAVIE)")), "sling bag", "shop name with brackets and spaces (regex safe)");
eq(fn("Shop for Full Bloom Coffee Pouch at APNA KIRANA on Vibe4You.", P("Shree Shyam Enterprises")), "Shop for Full Bloom Coffee Pouch on Vibe4You.", "Shop for X at <trade name> on Vibe4You");
eq(fn("Shop for Joy at Home Kit at StyleDash on Vibe4You.", P("StyleDash")), "Shop for Joy at Home Kit on Vibe4You.", "Shop for X at Y at <shop> keeps the product's own 'at'");
eq(fn("Plain text with no shop.", P("Prime Time")), "Plain text with no shop.", "text without a shop is unchanged");
eq(fn(undefined, P("Prime Time")), undefined, "undefined stays undefined");
eq(fn("Offered by Prime Time, Neemuch.", {}), "Offered by Prime Time, Neemuch.", "no storeName: nothing to cut (page never has this: API gives storeName)");
eq(fn("Hairstyle gel for lifestyle", P("Style")), "Hairstyle gel for lifestyle", "whole words only");
eq(fn("SKU 98765 43210 and UPC 917123456789 and Rs 9999912345", P("Prime Time")), "SKU 98765 43210 and UPC 917123456789 and Rs 9999912345", "SKU/UPC/price are not phones");
eq(fn("Call 98765 43210 for bulk orders.", P("X")), "for bulk orders.", "cued phone cut");
eq(fn("The life time warranty on the strap.", P("Life Time")), "The life time warranty on the strap.", "lower-case phrase kept");
eq(fn("Strap\n\u2022 Water resistant\n\u2022 Bezel", P("Prime Time")), "Strap\n\u2022 Water resistant\n\u2022 Bezel", "untouched text keeps its line breaks");
{ const t0 = Date.now(); fn("Shop for x" + " at x".repeat(1000), P("Prime Time")); fn("Shop for x" + " at y ".repeat(600), P("Prime Time")); fn("Call" + " ".repeat(3000) + "x", P("Prime Time")); eq(Date.now() - t0 < 500, true, "hostile text is fast"); }
console.log(`\nscrub: ${n - bad}/${n} passed`); process.exit(bad ? 1 : 0);
