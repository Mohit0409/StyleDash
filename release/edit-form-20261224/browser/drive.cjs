'use strict';
// Drives the real admin page against sandbox.py. usage: node drive.cjs PORT TOTP_SECRET OUTPUT_DIR [desktop|phone]
const crypto = require('node:crypto');
const fs = require('node:fs');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require('C:/movieXsuggestion/MyProject/StyleDash/node_modules/playwright');

const [port, secret, outDir, which] = process.argv.slice(2);
const base = `http://127.0.0.1:${port}`;
fs.mkdirSync(outDir, { recursive: true });

function totp(secretBase32) {
  const alphabet = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567';
  let bits = '';
  for (const char of secretBase32.replace(/=+$/, '')) bits += alphabet.indexOf(char).toString(2).padStart(5, '0');
  const bytes = Buffer.from(bits.match(/.{8}/g).map(byte => parseInt(byte, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(Date.now() / 30000)));
  const hmac = crypto.createHmac('sha1', bytes).update(counter).digest();
  const offset = hmac[hmac.length - 1] & 15;
  const code = (hmac.readUInt32BE(offset) & 0x7fffffff) % 1000000;
  return String(code).padStart(6, '0');
}

async function run(label, viewport) {
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport, isMobile: viewport.width < 600, deviceScaleFactor: 1 });
  const page = await context.newPage();
  const problems = [];
  page.on('pageerror', error => problems.push('pageerror: ' + error.message));
  page.on('console', message => { if (message.type() === 'error' && !/401 \(Unauthorized\)/.test(message.text())) problems.push('console: ' + message.text()); });
  const shot = async name => page.screenshot({ path: path.join(outDir, `${label}-${name}.png`), fullPage: false });
  const card = id => page.locator('.order-card', { has: page.locator('h3', { hasText: id }) });
  const dialog = page.locator('#admin-dialog');
  const field = name => dialog.locator(`[name="${name}"]`);
  const statusLine = () => page.locator('#app-status').innerText();
  const settle = async () => { await page.waitForLoadState('networkidle'); await page.waitForTimeout(300); };
  const submit = async () => { await page.locator('#admin-dialog-submit').click(); await settle(); };

  await page.goto(base + '/');
  await page.fill('#username', 'owner@example.test');
  await page.fill('#password', 'long administrator password 123');
  await page.locator('#password-form button[type="submit"], #password-form button').first().click();
  await page.waitForSelector('#totp-form:not([hidden])');
  await page.fill('#totp', totp(secret));
  await page.locator('#totp-form button[type="submit"], #totp-form button').first().click();
  await page.waitForSelector('#app-view:not([hidden])');
  if (await page.locator('[data-tab="orders"]').first().isVisible()) await page.locator('[data-tab="orders"]').first().click();
  await page.waitForSelector('.order-card');
  await settle();

  // 1. the list shows pending and to-return, and each order has ONE Edit button (no Edit Order / Edit Address)
  const names = await page.locator('.order-card [data-action^="edit-order"]').allInnerTexts();
  assert.ok(names.length >= 4 && names.every(text => text.trim() === 'Edit'), 'every card has one Edit button: ' + names.join(','));
  assert.equal(await page.getByText('Edit Address', { exact: true }).count(), 0);
  assert.equal(await page.getByText('Edit Order', { exact: true }).count(), 0);
  assert.match(await card('SD-20261220-BBBBBB').innerText(), /₹100 pending/);
  assert.match(await card('SD-20261220-CCCCCC').innerText(), /₹195 to return/);
  assert.equal(await page.locator('[data-quick="balance_pending"] strong').first().innerText(), '1');
  await shot('01-orders-list');

  // 2. the real case: SD-20261220-DA9620, update to the current price (no product change, no stock moves)
  await card('SD-20261220-DA9620').locator('[data-action="edit-order"]').click();
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Order SD-20261220-DA9620/);
  assert.match(await dialog.innerText(), /DELIVERY ADDRESS/);
  assert.match(await dialog.innerText(), /PRODUCT/);
  await shot('02-edit-form');
  await field('productMode').selectOption('reprice');
  await field('reason').fill('Price was kept at the old amount');
  await submit();
  assert.match(await dialog.innerText(), /Old total: Rs 1196/);
  const review = await dialog.innerText();
  for (const text of ['New total: Rs 1296', 'Already paid: Rs 1196', 'Difference: +Rs 100', 'Rs 100 will be pending', 'No stock moves', 'discount Rs 0', 'delivery charge Rs 1']) assert.ok(review.includes(text), 'review shows: ' + text + '\n' + review);
  assert.match(review, /Has the customer paid the pending Rs 100\?/);
  await shot('03-review-price');
  await field('paid').selectOption('later');
  await submit();
  assert.match(await statusLine(), /Rs 100 is pending/);
  const done = await card('SD-20261220-DA9620').innerText();
  assert.match(done, /₹1296/); assert.match(done, /₹100 pending/); assert.match(done, /Total ₹1296 · paid ₹1196/);
  assert.deepEqual((await card('SD-20261220-DA9620').locator('.status-badge').allInnerTexts()).map(t => t.toLowerCase()).filter(t => /paid/.test(t)), ['part paid'], 'never plain paid while pending');
  await shot('04-pending-order');
  await card('SD-20261220-DA9620').screenshot({ path: path.join(outDir, `${label}-04b-pending-card.png`) });

  // 3. leaving for delivery with a pending balance warns, and lets the owner continue
  const out = card('SD-20261220-DA9620').locator('[data-action="order-status"][data-value="out_for_delivery"]');
  if (await out.count()) {
    await out.click(); await dialog.waitFor();
    assert.match(await dialog.innerText(), /Rs 100 is still pending/);
    await shot('05-pending-warning');
    await submit();
    assert.match(await card('SD-20261220-DA9620').innerText(), /Out for delivery|out_for_delivery/i);
  }

  // 4. the parcel label shows the pending amount, never "Collect nothing"
  const parcel = await page.evaluate(() => {
    const order = currentOrders.find(item => item.id === 'SD-20261220-DA9620');
    return shippingLabel(order);
  });
  assert.deepEqual([parcel.codHeading, parcel.codText], ['Balance pending', 'PENDING ₹100']);

  // 5. record the pending payment of another order
  await card('SD-20261220-BBBBBB').locator('[data-action="record-balance-payment"]').click();
  await dialog.waitFor();
  await field('method').selectOption('upi');
  await field('reference').fill('UPI-BROWSER-001');
  await field('checked').selectOption('yes');
  await shot('06-record-payment');
  await submit();
  assert.match(await statusLine(), /Payment of Rs 100 recorded/);
  assert.doesNotMatch(await card('SD-20261220-BBBBBB').innerText(), /pending/);
  assert.match(await card('SD-20261220-BBBBBB').innerText(), /Fully paid/);

  // 6. record the return of another order
  await card('SD-20261220-CCCCCC').locator('[data-action="record-customer-return"]').click();
  await dialog.waitFor();
  await field('method').selectOption('upi');
  await field('reference').fill('UPI-RETURN-001');
  await field('checked').selectOption('yes');
  await shot('07-record-return');
  await submit();
  assert.match(await statusLine(), /Return of Rs 195 recorded/);
  assert.doesNotMatch(await card('SD-20261220-CCCCCC').innerText(), /to return/);

  // 7. product AND address in one save, paid now: change to CASIO F-91W-1 (Rs 1295) and a new street
  await card('SD-20261220-AAAAAA').locator('[data-action="edit-order"]').click();
  await dialog.waitFor();
  await field('productMode').selectOption('change');
  await field('q').fill('F-91W-1');
  await field('addressChange').selectOption('change');
  await field('street').fill('99 New Road');
  await field('reason').fill('Model sent and address corrected');
  await submit();
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Choose the new product/);
  const options = await field('product').locator('option').allInnerTexts();
  assert.ok(options.some(text => text.includes('CASIO F-91W-1')), options.join('|'));
  await field('product').selectOption({ index: options.findIndex(text => text.includes('CASIO F-91W-1')) });
  await submit();
  const both = await dialog.innerText();
  for (const text of ['Product: CASIO F-91WM-1B to CASIO F-91W-1', 'New total: Rs 1296', 'Stock moves', 'The delivery address is updated too']) assert.ok(both.includes(text), 'review shows: ' + text + '\n' + both);
  await field('paid').selectOption('now');
  await submit();
  await dialog.waitFor();
  assert.match(await dialog.innerText(), /Record the pending Rs 100/);
  await shot('08-pay-now');
  await field('method').selectOption('cash');
  await field('reference').fill('CASH-BROWSER-01');
  await field('checked').selectOption('yes');
  await submit();
  const saved = await card('SD-20261220-AAAAAA').innerText();
  assert.match(saved, /99 New Road/i); assert.match(saved, /CASIO F-91W-1/); assert.match(saved, /Fully paid/);
  await shot('09-product-and-address');

  // 8. nothing chosen is explained, and the form comes back with what was typed
  await card('SD-20261220-DDDDDD').locator('[data-action="edit-order"]').click();
  await dialog.waitFor();
  await field('reason').fill('Just looking');
  await submit();
  assert.match(await statusLine(), /Nothing is chosen yet/);
  assert.equal(await field('reason').inputValue(), 'Just looking');
  await dialog.locator('#admin-dialog-cancel').click().catch(() => page.locator('#admin-dialog-cancel').click());
  assert.deepEqual(problems, [], 'no page errors: ' + problems.join(' | '));
  await browser.close();
  console.log(`${label}: ok`);
}

(async () => {
  // Each run changes the seeded orders, so start a fresh sandbox for each width.
  if (which === 'phone') await run('phone', { width: 390, height: 844 });
  else await run('desktop', { width: 1280, height: 900 });
})().catch(error => { console.error(error); process.exit(1); });
