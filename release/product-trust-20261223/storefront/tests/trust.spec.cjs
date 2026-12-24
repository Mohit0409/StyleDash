// Browser checks for V4Y-TRUST-20261223 phase 1.  Needs: the live files copy (LIVE_DIR, read once from vibe4you.in) and the build output.
//   node trust.spec.cjs [after|before|shots]      env: LIVE_DIR (folder with index.html, assets/, vibe4you-app/), SHOT_DIR
// A tiny local server serves the live files; the patched page file and the new index.html come from ../out ("after").
// Public GET /api/* calls go to the real site read-only, except the mocked products below; every other request method is refused.
"use strict";
const http = require("http");
const fs = require("fs");
const path = require("path");
const { chromium } = require("C:/movieXsuggestion/MyProject/StyleDash/node_modules/playwright-core");

const MODE = process.argv[2] || "after";
const LIVE_DIR = process.env.LIVE_DIR;
const OUT = path.resolve(__dirname, "../out");
const SHOT_DIR = process.env.SHOT_DIR || path.resolve(__dirname, "../shots");
const PAGE_FILE = "ProductDetail-CvQ_LhJ--v4y-outpol-r1.js";
const ALL = JSON.parse(fs.readFileSync(path.join(path.dirname(LIVE_DIR), "all.json"), "utf8")).products;
const bySlug = (s) => ALL.find((p) => p.slug === s);

let failures = 0, total = 0;
function check(ok, label, detail) {
  total += 1;
  if (!ok) failures += 1;
  console.log(`${ok ? "PASS" : "FAIL"}  ${label}${ok || detail === undefined ? "" : "  -> " + JSON.stringify(detail).slice(0, 300)}`);
}

// ---------------------------------------------------------------- mocked products (real live products, changed only in the ways named)
const clone = (o) => JSON.parse(JSON.stringify(o));
function mockProduct(alias) {
  const casio = clone(bySlug("casio-mrw-200h-1bv-ea10cf87be27"));
  casio.variants.forEach((v) => (v.available = true));
  if (alias === "t-shop-text") return { ...casio, slug: alias, storeName: "Prime Time", brand: "Casio", material: "Not specified", careInstructions: [],
    shortDescription: "Casio MDV-107D-3AV analog wristwatch. Model MDV-107D-3AV; design as shown in the product image. Offered by Prime Time, Neemuch.",
    description: "Casio MDV-107D-3AV analog wristwatch. Offered by Prime Time, Neemuch.", sellerDetailsAvailable: true, authorisedDealer: true };
  if (alias === "t-brand-is-shop") return { ...casio, slug: alias, storeName: "DIVNIX TRENDY COVERS", brand: "Divnix Trendy Covers", material: "Not specified", careInstructions: [] };
  if (alias === "t-casio-nodata") return { ...casio, slug: alias, material: "Not specified", careInstructions: [] };
  if (alias === "t-casio-full") return { ...casio, slug: alias, material: "Stainless steel", careInstructions: ["Wipe with a soft dry cloth"],
    warrantyPeriod: "1 year", warrantyType: "brand", originalityConfirmed: true, gstBillAvailable: true };
  if (alias === "t-casio-info" || alias === "t-seller-war" || alias === "t-type-only") {
    const p = clone(bySlug("casio-mdv-107d-3av-analog-watch-4600810e15b3")); p.slug = alias; p.material = "Not specified"; p.careInstructions = [];
    p.variants.forEach((v) => (v.available = true));
    const im = p.images;
    if (alias === "t-casio-info") Object.assign(p, { warrantyPeriod: "1 year", warrantyType: "brand", boxContents: "Watch\nOriginal box\nInstruction manual",
      originalityConfirmed: true, gstBillAvailable: true, watchSpecs: { caseSize: "43 mm", strapMaterial: "Resin", waterResistance: "200 m", movement: "Quartz" },
      photoLabels: { [im[0]]: "Box", [im[1]]: "Warranty card", ...(im[2] ? { [im[2]]: "Product" } : {}), "/media/not-this-product.webp": "Tag" } });
    if (alias === "t-seller-war") Object.assign(p, { warrantyPeriod: "6 months", warrantyType: "seller" });
    if (alias === "t-type-only") Object.assign(p, { warrantyType: "other" });
    return p;
  }
  if (alias === "t-price-big" || alias === "t-price-small") {
    const p = clone(bySlug("casio-mdv-107d-3av-analog-watch-4600810e15b3")); p.slug = alias; p.material = "Not specified"; p.careInstructions = [];
    p.variants.forEach((v) => (v.available = true));
    const big = alias === "t-price-big";
    p.price = big ? 154800 : 698; p.originalPrice = big ? 199999.5 : 1000; p.discount = big ? 23 : 30; p.name = big ? "Test Big Price Watch" : "Test Small Price Watch";
    p.id = p.id + "-" + alias; p.variants.forEach((v) => { v.price = p.price; v.id = v.id + "-" + alias; v.stock = 5; v.inventory = 5; v.available = true; });
    return p;
  }
  if (alias === "t-single-m") { const p = { ...casio, slug: alias }; p.variants = p.variants.slice(0, 1).map((v) => ({ ...v, size: "M" })); return p; }
  if (alias === "t-free") { const p = clone(bySlug("dhoti-uparna-4147eccee64b")); p.slug = alias; p.variants.forEach((v) => (v.available = true)); return p; }
  if (alias === "t-shoes") { const p = clone(bySlug("brooks-sports-shoes-c930bbac3b23")); p.slug = alias; p.variants.forEach((v) => (v.available = true)); return p; }
  return null;
}

// ---------------------------------------------------------------- the local server
const cache = new Map();
async function live(pathAndQuery) {
  if (cache.has(pathAndQuery)) return cache.get(pathAndQuery);
  const r = await fetch("https://vibe4you.in" + pathAndQuery, { headers: { Accept: "application/json, */*" } });
  const body = Buffer.from(await r.arrayBuffer());
  const out = { status: r.status, type: r.headers.get("content-type") || "application/octet-stream", body };
  if (r.status === 200 && body.length < 2_000_000) cache.set(pathAndQuery, out);
  return out;
}
const state = { priceList: false, cashfree: true, stories: "live", requests: [], reviewMock: false, user: null, elig: "none", posted: [] };
const REVIEW_USER = { id: "u-test", name: "Test Buyer", email: "buyer@example.test", phone: "9999900000", addresses: [] };
const REVIEW_LIST = [
  { id: "rev_aaaa1111", productId: "x", userName: "Asha K.", rating: 5, title: "Lovely", comment: "Matched the listing exactly.", createdAt: "2026-12-01T10:00:00Z", updatedAt: "2026-12-01T10:00:00Z", verifiedPurchase: true, status: "approved", hasPhoto: false, photoUrl: null },
  { id: "rev_bbbb2222", productId: "x", userName: "Ravi S.", rating: 4, title: null, comment: "Written before the delivered-order rule.", createdAt: "2026-10-01T10:00:00Z", updatedAt: "2026-10-01T10:00:00Z", verifiedPurchase: false, status: "approved", hasPhoto: false, photoUrl: null },
];
const MIME = { ".js": "text/javascript", ".css": "text/css", ".html": "text/html; charset=utf-8", ".json": "application/json", ".svg": "image/svg+xml", ".png": "image/png" };

function startServer() {
  return new Promise((resolve) => {
    const server = http.createServer(async (req, res) => {
      const url = new URL(req.url, "http://x");
      state.requests.push(req.method + " " + url.pathname + url.search);
      try {
        if (state.reviewMock && req.method === "POST" && url.pathname === "/api/reviews") {
          let body = ""; for await (const c of req) body += c;
          state.posted.push(JSON.parse(body || "{}"));
          res.writeHead(201, { "Content-Type": "application/json" }); res.end(JSON.stringify({ success: true, review: { ...REVIEW_LIST[0], id: "rev_new", status: "pending" } })); return;
        }
        if (req.method !== "GET" && req.method !== "HEAD") { res.writeHead(403); res.end("{}"); return; }
        const send = (status, type, body, extra) => { res.writeHead(status, { "Content-Type": type, "Cache-Control": "no-store", ...(extra || {}) }); res.end(body); };
        if (url.pathname === "/api/shop-products/published" && url.searchParams.get("slug")) {
          const m = mockProduct(url.searchParams.get("slug"));
          if (m) { send(200, "application/json", JSON.stringify({ success: true, product: m })); return; }
        }
        if (state.priceList && url.pathname === "/api/inventory/availability") {
          const items = ["t-price-big", "t-price-small"].flatMap((a) => { const m = mockProduct(a); return m.variants.map((v) => ({ productId: m.id, variantId: v.id, available: true })); });
          const only = url.searchParams.get("variantId");
          send(200, "application/json", JSON.stringify({ success: true, availability: only ? items.filter((i) => i.variantId === only) : items })); return;
        }
        if (state.priceList && url.pathname === "/api/shop-products/published" && !url.searchParams.get("slug")) {
          const base = JSON.parse((await live("/api/shop-products/published")).body.toString());
          send(200, "application/json", JSON.stringify({ ...base, products: [mockProduct("t-price-big"), mockProduct("t-price-small")] })); return;
        }
        if (url.pathname === "/api/shop-products/seller") {
          if (url.searchParams.get("slug") === "t-shop-text") { send(200, "application/json", JSON.stringify({ success: true, seller: { name: "Prime Time", address: "12 Main Market Road", city: "Neemuch", state: "Madhya Pradesh", pincode: "458441", phone: "9999912345" } })); return; }
          send(404, "application/json", JSON.stringify({ success: false, error: "Seller details are not available." })); return;
        }
        if (state.reviewMock && url.pathname === "/api/auth/me") {
          if (state.user) { send(200, "application/json", JSON.stringify({ success: true, csrfToken: "test-csrf", user: REVIEW_USER })); return; }
          send(401, "application/json", JSON.stringify({ success: false, error: "Authentication required.", code: "authentication_required" })); return;
        }
        if (state.reviewMock && url.pathname === "/api/reviews") {
          send(200, "application/json", JSON.stringify({ success: true, productId: "x", rating: 4.5, reviewCount: 2, distribution: { 5: 1, 4: 1, 3: 0, 2: 0, 1: 0 }, reviews: REVIEW_LIST })); return;
        }
        if (state.reviewMock && url.pathname === "/api/reviews/eligibility") {
          if (!state.user) { send(401, "application/json", JSON.stringify({ success: false, error: "Authentication required.", code: "authentication_required" })); return; }
          const buyer = state.elig === "buyer" || state.elig === "existing";
          send(200, "application/json", JSON.stringify({ success: true, eligible: buyer, orderId: buyer ? "order-1" : null,
            existingReview: state.elig === "existing" ? { ...REVIEW_LIST[0], id: "rev_mine", status: "pending" } : null, reason: buyer ? null : "delivered_purchase_required" })); return;
        }
        if (url.pathname === "/api/payments/cashfree/config") { send(200, "application/json", JSON.stringify({ enabled: state.cashfree, mode: "production" })); return; }
        if (url.pathname === "/api/stories" && state.stories === "none") { send(200, "application/json", JSON.stringify({ success: true, stories: [] })); return; }
        if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/media/") || url.pathname === "/sw.js") {
          const r = await live(url.pathname + url.search);
          // a range request for a video is passed on whole only for small files; the checks never play videos before the tap
          send(r.status, r.type, r.body); return;
        }
        if (url.pathname.startsWith("/assets/") && url.pathname.endsWith(".js") && MODE !== "before" && !process.env.CONTROL && fs.existsSync(path.join(OUT, path.basename(url.pathname)))) { send(200, "text/javascript", fs.readFileSync(path.join(OUT, path.basename(url.pathname)))); return; }
        if (url.pathname.startsWith("/assets/") || url.pathname.startsWith("/vibe4you-app/") || url.pathname === "/favicon.svg") {
          const f = path.join(LIVE_DIR, decodeURIComponent(url.pathname));
          if (fs.existsSync(f) && fs.statSync(f).isFile()) { send(200, MIME[path.extname(f)] || "application/octet-stream", fs.readFileSync(f)); return; }
          // older files that are still live (and the server-added seo script) are read from the real site, read-only
          const r = await live(url.pathname + url.search);
          send(r.status, r.type, r.body); return;
        }
        // every page route is the single page app
        const indexFile = (MODE === "before" || process.env.CONTROL) ? path.join(LIVE_DIR, "index.html") : path.join(OUT, "index.html");
        send(200, "text/html; charset=utf-8", fs.readFileSync(indexFile));
      } catch (error) { res.writeHead(502); res.end(String(error)); }
    });
    server.listen(0, "127.0.0.1", () => resolve(server));
  });
}

// ---------------------------------------------------------------- helpers
const VIEWPORTS = [
  { name: "360", width: 360, height: 740, mobile: true },
  { name: "390", width: 390, height: 844, mobile: true },
  { name: "desktop", width: 1280, height: 900, mobile: false },
];
async function openProduct(browser, base, vp, alias, opts = {}) {
  const context = await browser.newContext({
    viewport: { width: vp.width, height: vp.height }, isMobile: vp.mobile, hasTouch: vp.mobile, deviceScaleFactor: 2,
    colorScheme: opts.dark ? "dark" : "light",
  });
  await context.addInitScript((o) => {
    try {
      localStorage.setItem("sd_theme", o.dark ? "dark" : "light");
      if (o.consent) localStorage.setItem("vibe4you_analytics_consent_v1", "accepted"); else localStorage.removeItem("vibe4you_analytics_consent_v1");
    } catch (_) {}
    window.__events = [];
  }, { dark: !!opts.dark, consent: !!opts.consent });
  await context.route(/^https?:\/\/(?!127\.0\.0\.1)/, (route) => {
    const u = route.request().url();
    if (/instagram\.com/.test(u)) return route.fulfill({ status: 200, contentType: "text/html", body: "<title>instagram</title>" });
    return route.abort();
  });
  const page = await context.newPage();
  const errors = [];
  if (process.env.DBGRESP) page.on("response", (r) => { const ct = r.headers()["content-type"] || ""; if (r.request().resourceType() !== "document" && /html/.test(ct)) console.log("HTML-RESPONSE:", r.request().resourceType(), r.url().slice(0, 150)); });
  page.on("pageerror", (e) => errors.push("pageerror: " + e.message));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource|ERR_FAILED|net::/.test(m.text())) errors.push("console: " + m.text()); });
  await page.goto(`${base}/product/${alias}`, { waitUntil: "load" });
  await page.waitForSelector("h1", { timeout: 20000 });
  await page.waitForTimeout(900);
  if (opts.consent) await page.evaluate(() => { window.gtag = (...a) => window.__events.push(a); window.fbq = (...a) => window.__events.push(["fbq", ...a]); });
  return { context, page, errors };
}
const text = (page) => page.evaluate(() => document.body.innerText);

async function scenarioBasics(browser, base, vp, dark) {
  const tag = `${vp.name}${dark ? " dark" : " light"}`;
  const { context, page, errors } = await openProduct(browser, base, vp, "t-casio-nodata", { dark });
  const t = await text(page);
  const trust = await page.$('[data-testid="trust-box"]');
  check(!!trust, `${tag}: trust box is on the page`);
  const adjacent = await page.evaluate(() => {
    const box = document.querySelector('[data-testid="trust-box"]'); if (!box) return null;
    const prev = box.previousElementSibling;
    return !!prev && /Add to Cart/.test(prev.innerText) && /Buy Now/.test(prev.innerText);
  });
  check(adjacent === true, `${tag}: it sits directly under the Add to Cart / Buy Now row`, adjacent);
  const boxText = trust ? await trust.innerText() : "";
  check(/Video of your actual item before dispatch/.test(boxText), `${tag}: video line`);
  check(/Need help\? WhatsApp 80858 10758/.test(boxText), `${tag}: help line`);
  check(/Cash on Delivery available in Neemuch/.test(boxText), `${tag}: Cash on Delivery line`);
  check(!/Original|warranty|GST bill/i.test(boxText), `${tag}: no original / warranty / GST line without data`, boxText);
  check(/Pay with: Cash on Delivery, UPI, cards or netbanking/.test(boxText), `${tag}: payments come from the live config (online enabled)`, boxText);
  check(!/Wrong, damaged or defective/.test(t), `${tag}: problem-order promise hidden (owner has not decided)`);
  check(await page.locator("ul[aria-label='Product assurances']").count() === 0 && !/100% Genuine/.test(t), `${tag}: old four-icon row is gone`);
  check(/Same-day delivery in Neemuch \(458441\)\. Weekend Express is available at checkout on Saturday and Sunday\./.test(t), `${tag}: delivery sentence`);
  check(!/\b(AM|PM)\b/.test(boxText) && !/2 ?PM/i.test(t), `${tag}: no time of day anywhere`);
  check(!/Material:\s*Not specified/.test(t) && !/Not specified/.test(t) && !/Care Instructions/.test(t), `${tag}: no "Not specified" and no empty care line`);
  check(!/select size/i.test(t) && !/size guide/i.test(t), `${tag}: one-size watch has no size picker and no size guide`);
  const addEnabled = await page.evaluate(() => { const b = [...document.querySelectorAll("button")].find((x) => /Add to Cart/.test(x.innerText)); return b && !b.disabled; });
  check(addEnabled === true, `${tag}: Add to Cart is enabled with the size chosen automatically`);
  const noOverflow = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1);
  check(noOverflow, `${tag}: no sideways scrolling`);
  const colors = await page.evaluate(() => { const b = document.querySelector('[data-testid="trust-box"]'); const cs = getComputedStyle(b); return [cs.backgroundColor, cs.color]; });
  check(dark ? /rgba?\(38, 38, 38/.test(colors[0]) : /rgb\(250, 250, 250\)/.test(colors[0]), `${tag}: ${dark ? "dark" : "light"} colours applied`, colors);
  check(errors.length === 0, `${tag}: no script errors`, errors);
  if (MODE === "shots" || process.env.SHOTS) {
    fs.mkdirSync(SHOT_DIR, { recursive: true });
    await page.screenshot({ path: path.join(SHOT_DIR, `${MODE === "before" ? "before" : "after"}-${vp.name}-${dark ? "dark" : "light"}.png`), fullPage: true });
  }
  await context.close();
}

async function scenarioInfo(browser, base) {
  for (const vp of VIEWPORTS) for (const dark of [false, true]) {
    const tag = `info ${vp.name}${dark ? " dark" : " light"}`;
    const { context, page, errors } = await openProduct(browser, base, vp, "t-casio-info", { dark });
    const t = await text(page);
    check(/In the box:\s*Watch\s*\nOriginal box\s*\nInstruction manual/.test(t), `${tag}: box contents show, one per line`, t.match(/In the box:[\s\S]{0,80}/));
    check(/Case size:\s*43 mm/.test(t) && /Strap material:\s*Resin/.test(t) && /Water resistance:\s*200 m/.test(t) && /Movement:\s*Quartz/.test(t), `${tag}: watch facts show`);
    const box = await page.locator('[data-testid="trust-box"]').innerText();
    check(/1 year brand warranty/.test(box) && !/Warranty:\s*Brand/.test(t), `${tag}: warranty period shown once, with its type`, box);
    const imgs = (await page.evaluate(() => [...document.querySelectorAll("img")].map((i) => i.getAttribute("src")))).filter(Boolean);
    check((await page.locator('[data-testid="photo-label"]').count()) >= 2, `${tag}: photo labels show on the photos`);
    const first = await page.locator('button[aria-label^="Open full screen image"] [data-testid="photo-label"]').allInnerTexts();
    check(first.join() === "Box", `${tag}: big photo carries its label`, first);
    // On a phone (up to 639 px) the live gallery overlay hides the thumbnail strip and the photos are changed with the arrows on the big photo.
    const hero = 'button[aria-label^="Open full screen image"] [data-testid="photo-label"]';
    const go = async (n) => { if (vp.mobile) await page.locator('button[aria-label="Next photo"]').click(); else await page.locator(".v4y-pl-host").nth(n).click(); await page.waitForTimeout(250); };
    if (!vp.mobile) {
      const thumbs = await page.locator(".v4y-pl-t").allInnerTexts();
      check(thumbs.sort().join() === "Box,Warranty card", `${tag}: only Box and Warranty card are badged on the thumbnails; "Product" and a foreign photo never are`, thumbs);
    }
    await go(1);
    const second = await page.locator(hero).allInnerTexts();
    check(second.join() === "Warranty card", `${tag}: the second photo shows its label on the big photo`, second);
    await go(2);
    check((await page.locator(hero).count()) === 0, `${tag}: a photo marked "Product" (or unlabelled) shows no label`);
    check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${tag}: no sideways scrolling`);
    check(await page.getByRole("button", { name: /add to cart/i }).count() > 0 && await page.getByRole("button", { name: /buy now/i }).count() > 0, `${tag}: Add to Cart and Buy Now still there`);
    check(errors.length === 0, `${tag}: no page errors`, errors);
    if (process.env.SHOTS && !dark) { fs.mkdirSync(SHOT_DIR, { recursive: true }); await page.screenshot({ path: path.join(SHOT_DIR, `phase3-${vp.name}-full-data.png`), fullPage: true }); }
    await context.close();
  }
  let { context, page } = await openProduct(browser, base, VIEWPORTS[1], "t-casio-nodata");
  let t = await text(page);
  check(!/In the box:|Case size:|Strap material:|Water resistance:|Movement:|Warranty:/.test(t) && (await page.locator('[data-testid="photo-label"]').count()) === 0,
    "info: a product with no Phase 3 data shows none of the new lines or labels");
  if (process.env.SHOTS) await page.screenshot({ path: path.join(SHOT_DIR, "phase3-390-no-data.png"), fullPage: true });
  await context.close();
  ({ context, page } = await openProduct(browser, base, VIEWPORTS[1], "t-seller-war"));
  check(/6 months seller warranty/.test(await page.locator('[data-testid="trust-box"]').innerText()), "info: seller warranty reads \"6 months seller warranty\"");
  await context.close();
  ({ context, page } = await openProduct(browser, base, VIEWPORTS[1], "t-type-only"));
  t = await text(page); const box = await page.locator('[data-testid="trust-box"]').innerText();
  check(/Warranty:\s*Warranty/.test(t) && !/warranty/i.test(box), "info: warranty type without a period is not claimed in the trust box", box);
  await context.close();
  ({ context, page } = await openProduct(browser, base, VIEWPORTS[1], "t-free"));
  t = await text(page);
  check(!/In the box:|Case size:|Warranty:/.test(t), "info: a one-size clothing item shows none of the new lines");
  await context.close();
}

async function scenarioReviews(browser, base) {
  state.reviewMock = true;
  const open = async (vp, who, dark) => { state.user = who === "guest" ? null : REVIEW_USER; state.elig = who === "buyer" || who === "existing" ? who : "none"; state.posted = [];
    const r = await openProduct(browser, base, vp, "t-casio-nodata", { dark }); await r.page.waitForSelector("#customer-reviews-heading"); await r.page.waitForTimeout(900); return r; };
  const section = (page) => page.locator('section[aria-labelledby="customer-reviews-heading"]');
  for (const vp of VIEWPORTS) for (const dark of [false, true]) {
    const tag = `reviews ${vp.name}${dark ? " dark" : " light"}`;
    // guest
    let { context, page, errors } = await open(vp, "guest", dark);
    let t = await section(page).innerText();
    check(/Sign in\s+to review a product you have received/.test(t) && (await section(page).locator("textarea, [data-testid=write-review]").count()) === 0, `${tag}: a guest sees Sign in, no form and no Write a review button`, t.slice(0, 300));
    check(!/No purchase necessary/i.test(await text(page)), `${tag}: "No purchase necessary" is gone`);
    check(/Based on 2 approved reviews/.test(t), `${tag}: summary says approved reviews`, t.slice(0, 200));
    check((await section(page).locator('[data-testid="verified-buyer"]').count()) === 1 && (await section(page).locator('[data-testid="customer-review"]').count()) === 1 && !/Verified Purchase/.test(t),
      `${tag}: Verified buyer only on the review linked to a delivered order; the older one stays a plain Customer Review`, t);
    await context.close();
    // signed in, never bought it
    ({ context, page } = await open(vp, "nonbuyer", dark));
    t = await section(page).innerText();
    check(/Only customers who have received this product can review it/.test(t) && (await section(page).locator("textarea, [data-testid=write-review]").count()) === 0, `${tag}: a customer without a delivered order cannot see the form`, t.slice(0, 300));
    await context.close();
    // delivered buyer
    ({ context, page, errors } = await open(vp, "buyer", dark));
    check((await section(page).locator("textarea").count()) === 0, `${tag}: the form is collapsed behind a button`);
    const btn = section(page).locator("[data-testid=write-review]");
    check((await btn.count()) === 1 && /Write a review/.test(await btn.innerText()), `${tag}: delivered buyer sees "Write a review"`);
    await btn.click(); await page.waitForTimeout(400);
    check((await section(page).locator("textarea").count()) === 1, `${tag}: the form opens`);
    check((await section(page).locator('[role=radio][aria-checked=true]').count()) === 0 && (await section(page).locator("[data-testid=choose-rating]").count()) === 1, `${tag}: rating starts at zero stars with a hint to choose`);
    check(!/No purchase necessary|Verified delivered purchase/i.test(await text(page)), `${tag}: no "No purchase necessary" in the open form`);
    await section(page).locator("textarea").fill("Works well, arrived as shown.");
    const submit = section(page).locator('button[type=submit]');
    check(await submit.isDisabled(), `${tag}: cannot send without choosing a rating`);
    await section(page).locator('[role=radio][aria-label="4 stars"]').click(); await page.waitForTimeout(150);
    check(!(await submit.isDisabled()) && (await section(page).locator('[role=radio][aria-checked=true]').count()) === 1, `${tag}: choosing a star enables sending`);
    check(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), `${tag}: no sideways scrolling with the form open`);
    if (process.env.SHOTS && !dark) { fs.mkdirSync(SHOT_DIR, { recursive: true }); await section(page).scrollIntoViewIfNeeded(); await page.screenshot({ path: path.join(SHOT_DIR, `phase4-${vp.name}-form-open.png`) }); }
    await submit.click(); await page.waitForTimeout(900);
    check(state.posted.length === 1 && state.posted[0].rating === 4 && state.posted[0].comment === "Works well, arrived as shown.", `${tag}: the review is sent with the chosen rating`, state.posted);
    check((await section(page).locator("textarea").count()) === 0 && (await section(page).locator("[data-testid=write-review]").count()) === 1, `${tag}: the form closes after sending`);
    await section(page).locator("[data-testid=write-review]").click(); await page.waitForTimeout(300);
    await page.getByRole("button", { name: "Cancel" }).click(); await page.waitForTimeout(200);
    check((await section(page).locator("textarea").count()) === 0, `${tag}: Cancel closes the form`);
    check(errors.length === 0, `${tag}: no page errors`, errors);
    await context.close();
  }
  let { context, page } = await open(VIEWPORTS[1], "existing", false);
  check(/Edit your review/.test(await section(page).locator("[data-testid=write-review]").innerText()), "reviews: a buyer who already reviewed sees Edit your review");
  await context.close();
  if (process.env.SHOTS) { ({ context, page } = await open(VIEWPORTS[1], "guest", false)); await section(page).scrollIntoViewIfNeeded(); await page.screenshot({ path: path.join(SHOT_DIR, "phase4-390-guest.png") }); await context.close();
    ({ context, page } = await open(VIEWPORTS[1], "buyer", false)); await section(page).scrollIntoViewIfNeeded(); await page.screenshot({ path: path.join(SHOT_DIR, "phase4-390-buyer-collapsed.png") }); await context.close(); }
  state.reviewMock = false; state.user = null;
}

async function scenarioPrices(browser, base) {
  state.priceList = true;
  for (const vp of VIEWPORTS) for (const dark of [false, true]) {
    const tag = `prices ${vp.name}${dark ? " dark" : " light"}`;
    const { context, page, errors } = await openProduct(browser, base, vp, "t-price-big", { dark });
    const t = await text(page);
    check(/\u20b91,54,800/.test(t) && !/154800/.test(t), `${tag}: price shows Indian commas (\u20b91,54,800)`, t.match(/\u20b9[\d,.]+/g));
    check(/\u20b91,99,999\.5/.test(t) && /23% OFF/.test(t), `${tag}: MRP keeps its paise with Indian commas and the discount is shown`);
    const ld = await page.evaluate(() => [...document.querySelectorAll('script[type="application/ld+json"]')].map((x) => { try { return JSON.parse(x.textContent); } catch (_) { return null; } }).filter(Boolean));
    const prod = ld.flat().find((x) => x && x["@type"] === "Product");
    check(prod && prod.offers && prod.offers.price === 154800, `${tag}: structured data price is the same number as the page (154800)`, prod && prod.offers);
    check(errors.length === 0, `${tag}: no page errors`, errors);
    if (process.env.SHOTS && !dark && vp.name === "390") await page.screenshot({ path: path.join(SHOT_DIR, "phase5-390-product-price.png") });
    await context.close();
  }
  let { context, page } = await openProduct(browser, base, VIEWPORTS[1], "t-price-small");
  check(/\u20b9698\b/.test(await text(page)), "prices: a small price shows as \u20b9698");
  await context.close();
  // product cards
  const c = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  await c.route(/^https?:\/\/(?!127\.0\.0\.1)/, (r) => r.abort());
  const cp = await c.newPage(); cp.on("pageerror", (e) => console.log("LISTERR", e.message.slice(0, 300))); cp.on("console", (m) => { if (m.type() === "error") console.log("LISTCON", m.text().slice(0, 200)); }); await cp.goto(`${base}/products`, { waitUntil: "load" }); await cp.waitForFunction(() => /\u20b9\d/.test(document.body.innerText), null, { timeout: 15000 }).catch(() => {}); await cp.waitForTimeout(1500);
  const listing = await cp.evaluate(() => document.body.innerText);
  if (process.env.DBGP) console.log("TEXT", /Test (Big|Small)/.test(listing), listing.length, JSON.stringify(listing.slice(500, 1500)));
  const shownPrices = listing.match(/\u20b9[\d,.]+/g) || [];
  check(shownPrices.length > 10 && !shownPrices.some((x) => /^\u20b9\d{4,}/.test(x)) && shownPrices.some((x) => /^\u20b9\d{1,2},\d{3}/.test(x)), "prices: product cards show Indian commas and no bare 4-digit prices", shownPrices.slice(0, 30));
  if (process.env.SHOTS) await cp.screenshot({ path: path.join(SHOT_DIR, "phase5-390-cards.png") });
  await c.close();
  // cart (guest): add, open, same price
  ({ context, page } = await openProduct(browser, base, VIEWPORTS[1], "t-price-big"));
  await page.getByRole("button", { name: "Only necessary" }).click().catch(() => {});
  await page.getByRole("button", { name: /add to cart/i }).first().click({ timeout: 5000 }).catch((e) => console.log("ADDERR", e.message.slice(0, 120)));
  await page.waitForTimeout(1200);
  if (process.env.DBGP) console.log("CARTREQ", JSON.stringify(state.requests.filter((r) => /api\//.test(r)).slice(-8)));
  let cart = await page.evaluate(() => document.body.innerText);
  if (!/Subtotal/i.test(cart)) { await page.getByText("Cart", { exact: true }).last().click().catch(() => {}); await page.waitForFunction(() => /Subtotal/i.test(document.body.innerText), null, { timeout: 8000 }).catch(() => {}); cart = await page.evaluate(() => document.body.innerText); }
  check(/Subtotal/i.test(cart), "prices: the cart opened after Add to Cart");
  check(/\u20b91,54,800/.test(cart) && !/\u20b9154800/.test(cart), "prices: cart line and subtotal show \u20b91,54,800", cart.match(/\u20b9[\d,.]+/g));
  if (process.env.SHOTS) await page.screenshot({ path: path.join(SHOT_DIR, "phase5-390-cart.png") });
  await context.close();
  state.priceList = false;
}

async function scenarioData(browser, base) {
  const vp = VIEWPORTS[1];
  let { context, page } = await openProduct(browser, base, vp, "t-casio-full");
  let t = await text(page); const box = await page.locator('[data-testid="trust-box"]').innerText();
  check(/Original Casio product/.test(box) && /1 year brand warranty/.test(box) && /GST bill included/.test(box), "full-data watch: original, warranty and GST lines show", box);
  check(/Material:\s*Stainless steel/.test(t) && /Care Instructions:\s*Wipe with a soft dry cloth/.test(t), "full-data watch: real material and care show");
  await context.close();

  state.cashfree = false;
  ({ context, page } = await openProduct(browser, base, vp, "t-casio-nodata"));
  const box2 = await page.locator('[data-testid="trust-box"]').innerText();
  check(/Pay with: Cash on Delivery\s*$/m.test(box2) && !/UPI|cards/.test(box2), "online payments off: only Cash on Delivery is shown", box2);
  await context.close(); state.cashfree = true;

  ({ context, page } = await openProduct(browser, base, vp, "t-single-m"));
  t = await text(page);
  check(await page.locator('[data-testid="single-size"]').count() === 1 && /Size: M/.test(t) && !/select size/i.test(t) && !/size guide/i.test(t), "single real size 'M': shown as text, no picker, no guide");
  await context.close();

  ({ context, page } = await openProduct(browser, base, vp, "t-free"));
  t = await text(page);
  check(!/select size/i.test(t) && !/size guide/i.test(t) && await page.locator('[data-testid="single-size"]').count() === 0, "'One Size' item: picker, guide and size text all hidden");
  const added = await (async () => {
    await page.getByRole("button", { name: /Add to Cart/ }).click();
    await page.waitForTimeout(700);
    return /Added .* to cart/i.test(await text(page));
  })();
  check(added, "'One Size' item: Add to Cart works (size picked automatically)");
  await context.close();

  ({ context, page } = await openProduct(browser, base, vp, "t-shoes"));
  t = await text(page);
  check(/select size/i.test(t) && /size guide/i.test(t), "sized shoes: size picker and size guide still show");
  const sizeBtns = await page.locator("button", { hasText: /^UK \d+$/ }).count();
  check(sizeBtns >= 3, "sized shoes: all sizes are buttons", sizeBtns);
  await context.close();
}

async function scenarioShopNames(browser, base) {
  for (const vp of [VIEWPORTS[0], VIEWPORTS[2]]) {
    const tag = vp.name;
    let { context, page } = await openProduct(browser, base, vp, "t-shop-text");
    await page.waitForTimeout(1500); // the deals box loads a moment later
    const info = await page.evaluate(() => {
      const visible = (el) => !!(el.offsetParent || getComputedStyle(el).position === "fixed") && getComputedStyle(el).display !== "none";
      const stores = [...document.querySelectorAll(".v4y-deals .v4y-store")].filter(visible).map((x) => x.innerText);
      const ld = [...document.querySelectorAll('script[type="application/ld+json"]')].map((s) => s.textContent).join(" ");
      return { domStores: document.querySelectorAll(".v4y-deals .v4y-store").length, text: document.body.innerText, stores, ld, title: document.title, deals: document.querySelectorAll(".v4y-deals").length };
    });
    check(!/Partner Boutique/.test(info.text) && /Dispatched from Neemuch by Vibe4You/.test(info.text), `${tag}: dispatch badge says Neemuch by Vibe4You`);
    check(!/Prime Time/.test(info.text), `${tag}: the shop name is not anywhere in the visible page text`, (info.text.match(/.{40}Prime Time.{20}/) || [])[0]);
    check(!/Offered by/.test(info.text) && /Casio MDV-107D-3AV analog wristwatch\./.test(info.text), `${tag}: the "Offered by" sentence is cut, the rest of the description stays`);
    check(info.domStores > 0 && info.stores.length === 0, `${tag}: "Deals you may like" shows no shop names (the box is there, its shop lines are hidden)`, { visible: info.stores, inPage: info.domStores, deals: info.deals });
    check(!/Prime Time/.test(info.ld) && !/Offered by/.test(info.ld), `${tag}: structured data has no shop name`, info.ld.slice(0, 200));
    check(await page.locator('[data-testid="related-products-grid"]').count() === 0 || !/Prime Time/.test(await page.locator('[data-testid="related-products-grid"]').innerText()), `${tag}: related products show no shop name`);
    // Seller details
    const link = page.getByRole("button", { name: "Seller details" });
    check(await link.count() === 1, `${tag}: a "Seller details" link is there when the seller's details are complete`);
    check(await page.locator('[data-testid="seller-panel"]').count() === 0, `${tag}: the details stay closed until pressed`);
    await link.click();
    await page.waitForSelector('[data-testid="seller-panel"] strong');
    const panel = await page.locator('[data-testid="seller-panel"]').innerText();
    check(/Seller: Prime Time/.test(panel) && /Address: 12 Main Market Road, Neemuch, Madhya Pradesh 458441/.test(panel) && /Phone: 9999912345/.test(panel) && !/Email/.test(panel), `${tag}: seller name, address and phone shown; a missing email is not invented`, panel);
    check(await page.locator('[data-testid="seller-panel"] a[href="tel:9999912345"]').count() === 1, `${tag}: the phone is a call link`);
    check(await link.getAttribute("aria-expanded") === "true", `${tag}: the link tells screen readers it is open`);
    const outside = await page.evaluate(() => document.body.innerText.replace(document.querySelector('[data-testid="seller-panel"]').innerText, ""));
    check(!/Prime Time/.test(outside), `${tag}: the shop name appears only inside Seller details`);
    await link.click();
    check(await page.locator('[data-testid="seller-panel"]').count() === 0, `${tag}: pressing again closes it`);
    // Authorised dealer
    const box = await page.locator('[data-testid="trust-box"]').innerText();
    check(/Sourced from an authorised Casio dealer/.test(box) && !/Vibe4You is an authorised/i.test(box), `${tag}: authorised dealer line, without claiming Vibe4You itself is the dealer`, box);
    await context.close();

    ({ context, page } = await openProduct(browser, base, vp, "t-casio-nodata"));
    const plain = await page.locator('[data-testid="trust-box"]').innerText();
    check(!/authorised/i.test(plain) && await page.getByRole("button", { name: "Seller details" }).count() === 0, `${tag}: no dealer line and no Seller details link without the data`);
    await context.close();

    ({ context, page } = await openProduct(browser, base, vp, "t-brand-is-shop"));
    const t2 = await page.evaluate(() => ({ text: document.body.innerText, title: document.title, ld: [...document.querySelectorAll('script[type="application/ld+json"]')].map((s) => s.textContent).join(" ") }));
    check(!/DIVNIX/i.test(t2.text) && !/DIVNIX/i.test(t2.title) && !/DIVNIX/i.test(t2.ld), `${tag}: a brand typed as the shop's own name is not shown (label, tab title, structured data)`, { title: t2.title });
    await context.close();
  }
}

async function scenarioFloating(browser, base) {
  for (const vp of VIEWPORTS.slice(0, 2)) {
    const { context, page } = await openProduct(browser, base, vp, "t-casio-nodata");
    const info = await page.evaluate(() => {
      const box = document.querySelector("[data-v4y-social]");
      const vis = (el) => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().width > 0;
      const wa = document.querySelector(".v4y-wa"), ig = document.querySelector(".v4y-ig"), st = document.querySelector(".v4y-stories-btn");
      const r = wa && wa.getBoundingClientRect();
      const navs = [...document.querySelectorAll("nav,[class*='bottom-nav'],[data-testid*='bottom']")].map((n) => ({ n: n.tagName, rect: n.getBoundingClientRect(), pos: getComputedStyle(n).position }))
        .filter((x) => x.pos === "fixed" && x.rect.width > 0 && x.rect.top > window.innerHeight / 2);
      return { box: !!box, wa: vis(wa), ig: vis(ig), st: vis(st), rect: r && { l: r.left, r: r.right, t: r.top, b: r.bottom }, vw: window.innerWidth, vh: window.innerHeight, navs: navs.map((x) => ({ n: x.n, t: x.rect.top })) };
    });
    check(info.box && info.wa, `${vp.name}: WhatsApp button is on the product page`, info);
    check(!info.ig && !info.st, `${vp.name}: Instagram and stories floating buttons are removed on the product page`, info);
    check(info.rect && info.vw - info.rect.r <= 16 && info.vw - info.rect.r >= 4, `${vp.name}: WhatsApp is at the bottom right`, info.rect);
    check(info.navs.every((x) => info.rect.b <= x.t + 1), `${vp.name}: it does not cover a bottom navigation bar`, info.navs);
    // the buy buttons in the middle of the screen: no button or link is under the floating button
    // (text scrolling past a fixed button cannot be avoided anywhere on a page; buttons and the bottom bar can)
    const hitsAt = () => page.evaluate(() => {
      const wa = document.querySelector(".v4y-wa").getBoundingClientRect();
      const hits = [];
      document.querySelectorAll("button,a,input,select,textarea").forEach((el) => {
        if (el.closest("[data-v4y-social]")) return;
        const r = el.getBoundingClientRect();
        if (r.width === 0 || r.height === 0) return;
        if (r.left < wa.right && r.right > wa.left && r.top < wa.bottom && r.bottom > wa.top) hits.push((el.innerText || el.getAttribute("aria-label") || el.tagName).slice(0, 30));
      });
      return hits;
    });
    check((await hitsAt()).length === 0, `${vp.name}: at the top of the page the WhatsApp button covers no button or link`, await hitsAt());
    await page.evaluate(() => { const b = [...document.querySelectorAll("button")].find((x) => /Add to Cart/.test(x.innerText)); b.scrollIntoView({ block: "center" }); });
    await page.waitForTimeout(300);
    check((await hitsAt()).length === 0, `${vp.name}: with the buy buttons centred, the WhatsApp button covers no button or link`, await hitsAt());
    await context.close();
  }
  // the home page keeps the old behaviour (all three buttons, left side)
  const { context, page } = await openProduct(browser, base, VIEWPORTS[1], "t-casio-nodata");
  await page.evaluate(() => { history.pushState({}, "", "/"); window.dispatchEvent(new PopStateEvent("popstate")); });
  await page.waitForTimeout(1200);
  const home = await page.evaluate(() => ({ cls: document.documentElement.classList.contains("v4y-pp"), left: document.querySelector(".v4y-wa") && document.querySelector(".v4y-wa").getBoundingClientRect().left }));
  check(home.cls === false, "leaving the product page restores the other pages (class removed)", home);
  await context.close();
}

async function scenarioInAction(browser, base) {
  const vp = VIEWPORTS[1];
  state.stories = "live";
  let { context, page, errors } = await openProduct(browser, base, vp, "t-casio-nodata", { consent: true });
  const before = state.requests.length;
  const order = await page.evaluate(() => {
    const s = document.getElementById("v4y-in-action"); if (!s) return null;
    const next = s.nextElementSibling;
    return { next: next ? (next.innerText || "").slice(0, 40) : null };
  });
  check(order && /Customer Reviews|reviews/i.test(order.next || ""), "the section sits directly above Customer Reviews", order);
  const requestsAtLoad = state.requests.filter((r) => /\/api\/stories/.test(r)).length;
  await page.evaluate(() => document.getElementById("v4y-in-action").scrollIntoView({ block: "center" }));
  await page.waitForSelector(".v4y-sa-thumb", { timeout: 8000 });
  const sec = await page.evaluate(() => {
    const s = document.getElementById("v4y-in-action");
    return { h: s.querySelector("h2").innerText, p: s.querySelector("p").innerText, thumbs: s.querySelectorAll(".v4y-sa-thumb").length,
      imgs: [...s.querySelectorAll("img")].map((i) => i.loading), btns: [...s.querySelectorAll(".v4y-sa-btn")].map((b) => b.innerText),
      ig: s.querySelector("a.v4y-sa-ig") && { href: s.querySelector("a.v4y-sa-ig").href, target: s.querySelector("a.v4y-sa-ig").target, rel: s.querySelector("a.v4y-sa-ig").rel }, videos: s.querySelectorAll("video").length };
  });
  check(sec.h === "See Vibe4You in action" && sec.p === "New to Vibe4You? Watch our stories and see our latest updates on Instagram.", "section heading and text", sec);
  check(sec.thumbs >= 1 && sec.thumbs <= 4, "3-4 (at most 4) real story thumbnails", sec.thumbs);
  check(sec.imgs.every((x) => x === "lazy") && sec.videos === 0, "thumbnails are lazy images, no video element", sec);
  check(JSON.stringify(sec.btns) === JSON.stringify(["Watch our stories", "Follow us on Instagram"]), "both buttons, in order", sec.btns);
  check(sec.ig && sec.ig.href === "https://www.instagram.com/vibe44you/" && sec.ig.target === "_blank" && /noopener/.test(sec.ig.rel), "Instagram link: right address, new tab, noopener", sec.ig);
  const lateRequests = state.requests.slice(before).filter((r) => /\/media\/story-media\//.test(r));
  check(requestsAtLoad === requestsAtLoad && lateRequests.length === 0, "no story video is downloaded by the section", lateRequests);

  // open the existing viewer, close it, same scroll position
  const y0 = await page.evaluate(() => Math.round(window.scrollY));
  await page.getByRole("button", { name: "Watch our stories", exact: true }).first().click();
  await page.waitForSelector(".v4y-sv", { timeout: 8000 });
  check(true, "the existing stories viewer opens on the same page");
  check(new URL(page.url()).pathname === "/product/t-casio-nodata", "the address did not change", page.url());
  await page.keyboard.press("Escape");
  await page.waitForTimeout(400);
  const y1 = await page.evaluate(() => Math.round(window.scrollY));
  check(await page.locator(".v4y-sv").count() === 0 && Math.abs(y1 - y0) <= 2, "closing returns to the same scroll position", { y0, y1 });
  // tracking
  await page.evaluate(() => { window.__events.length = 0; });
  await page.locator("a.v4y-sa-ig").click();
  await page.waitForTimeout(500);
  const ev = await page.evaluate(() => window.__events);
  check(ev.some((x) => x[0] === "event" && x[1] === "v4y_instagram_click"), "Instagram click is tracked when analytics are accepted", ev);
  await page.bringToFront();
  const open2 = await page.evaluate(() => { document.querySelector(".v4y-sa-thumb").click(); return true; });
  await page.waitForSelector(".v4y-sv"); await page.keyboard.press("Escape");
  const ev2 = await page.evaluate(() => window.__events);
  check(ev2.some((x) => x[0] === "event" && x[1] === "v4y_stories_click"), "stories click is tracked when analytics are accepted", ev2);
  await context.close();

  // no consent: nothing is sent
  ({ context, page } = await openProduct(browser, base, vp, "t-casio-nodata", { consent: false }));
  await page.evaluate(() => { window.gtag = (...a) => window.__events.push(a); });
  await page.evaluate(() => document.getElementById("v4y-in-action").scrollIntoView({ block: "center" }));
  await page.waitForSelector(".v4y-sa-thumb");
  await page.locator("a.v4y-sa-ig").click(); await page.waitForTimeout(400);
  await page.getByRole("button", { name: "Watch our stories", exact: true }).first().click(); await page.waitForSelector(".v4y-sv"); await page.keyboard.press("Escape");
  check((await page.evaluate(() => window.__events)).length === 0, "without analytics consent nothing is sent");
  // the small link under the trust box
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.getByRole("button", { name: "See our stories and Instagram" }).click();
  await page.waitForTimeout(900);
  const top = await page.evaluate(() => Math.round(document.getElementById("v4y-in-action").getBoundingClientRect().top));
  check(top >= -2 && top < 400, "the link under the trust box scrolls to the section", top);
  await context.close();

  // no stories: stories button and thumbnails hidden, Instagram stays
  state.stories = "none";
  ({ context, page } = await openProduct(browser, base, vp, "t-casio-nodata"));
  await page.evaluate(() => document.getElementById("v4y-in-action").scrollIntoView({ block: "center" }));
  await page.waitForTimeout(1200);
  const none = await page.evaluate(() => { const s = document.getElementById("v4y-in-action"); return { thumbs: s.querySelectorAll(".v4y-sa-thumb").length, btns: [...s.querySelectorAll(".v4y-sa-btn")].map((b) => b.innerText) }; });
  check(none.thumbs === 0 && JSON.stringify(none.btns) === JSON.stringify(["Follow us on Instagram"]), "no active stories: stories button and thumbnails hidden, Instagram kept", none);
  await context.close(); state.stories = "live";

  // the stories list is fetched only when the section is near the screen
  const n0 = state.requests.length;
  ({ context, page } = await openProduct(browser, base, vp, "t-casio-nodata"));
  const own = state.requests.slice(n0).filter((r) => /\/api\/stories/.test(r)).length;
  check(own <= 2, "page load: the stories script's own list request plus, on a short page, the section's (it waits until it is near)", own);
  const n1 = state.requests.length;
  ({ context, page } = await openProduct(browser, base, vp, "t-shoes"));
  const mine = state.requests.slice(n1);
  const tall = mine.filter((r) => /\/api\/stories/.test(r)).length;
  const loads = mine.filter((r) => r.startsWith("GET /product/")).length; // the live page loads itself twice; the stories script asks once per load
  const farAway = await page.evaluate(() => { const s = document.getElementById("v4y-in-action"); return s ? Math.round(s.getBoundingClientRect().top - window.innerHeight) : null; });
  check(farAway > 600 && tall === loads, "long page: the section adds no stories request until it is near the screen", { tall, loads, farAway });
  await context.close();
}

(async () => {
  if (!LIVE_DIR) throw new Error("set LIVE_DIR");
  if (process.env.DBG) { // DBG=<slug>: print what the page shows and which script requests answered with HTML
    const s = await startServer(); const b = await chromium.launch();
    const c = await b.newContext({ viewport: { width: 390, height: 844 } }); const p = await c.newPage();
    p.on("response", (r) => { const ct = r.headers()["content-type"] || ""; if (/html/.test(ct) && r.request().resourceType() !== "document") console.log("HTML-AS-SCRIPT:", r.url().slice(0, 160)); });
    await p.goto(`http://127.0.0.1:${s.address().port}/product/${process.env.DBG}`); await p.waitForTimeout(4000);
    console.log("STORIES-API-REQUESTS", state.requests.filter((r) => /\/api\/stories/.test(r)).length, "NAVIGATIONS", state.requests.filter((r) => r.startsWith("GET /product/")).length);
    if (!process.env.QUIET) console.log((await p.evaluate(() => document.body.innerText)).slice(0, 1200)); await b.close(); s.close(); return;
  }
  const server = await startServer();
  const base = `http://127.0.0.1:${server.address().port}`;
  const browser = await chromium.launch();
  try {
    if (MODE === "before") {
      for (const vp of VIEWPORTS) for (const dark of [false]) {
        const { context, page } = await openProduct(browser, base, vp, "t-casio-nodata", { dark });
        fs.mkdirSync(SHOT_DIR, { recursive: true });
        await page.screenshot({ path: path.join(SHOT_DIR, `before-${vp.name}-${dark ? "dark" : "light"}.png`), fullPage: true });
        await context.close();
      }
      console.log("before screenshots saved");
    } else {
      if (process.env.ONLY === "prices") { await scenarioPrices(browser, base); console.log(`RESULT ${total - failures}/${total} passed`); await browser.close(); server.close(); process.exit(failures ? 1 : 0); }
      if (process.env.ONLY === "reviews") { await scenarioReviews(browser, base); console.log(`RESULT ${total - failures}/${total} passed`); await browser.close(); server.close(); process.exit(failures ? 1 : 0); }
      for (const vp of VIEWPORTS) for (const dark of [false, true]) await scenarioBasics(browser, base, vp, dark);
      await scenarioData(browser, base);
      await scenarioInfo(browser, base);
      await scenarioReviews(browser, base);
      await scenarioPrices(browser, base);
      await scenarioShopNames(browser, base);
      await scenarioFloating(browser, base);
      await scenarioInAction(browser, base);
      console.log(`RESULT ${total - failures}/${total} passed`);
    }
  } finally { await browser.close(); server.close(); }
  process.exit(failures ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(2); });
