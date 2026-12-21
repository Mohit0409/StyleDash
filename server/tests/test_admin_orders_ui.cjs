'use strict';
// Display rules of the admin Orders page. Run: node --test server/tests/test_admin_orders_ui.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const script = fs.readFileSync(path.join(__dirname, '../admin/admin.js'), 'utf8');
const escapeLine = script.split('\n').find(line => line.startsWith('const escapeText ='));
const start = script.indexOf('// ADMIN-DISPLAY-HELPERS-START');
const end = script.indexOf('// ADMIN-DISPLAY-HELPERS-END');
assert.ok(escapeLine && start >= 0 && end > start, 'the display helper block must exist');
const context = {};
// `const` values are not added to the context object, so read them with an expression.
const phoneStart = script.indexOf('function normalizeWhatsAppPhone(');
const phoneEnd = script.indexOf('function whatsAppContact(');
const reasonsLine = script.split('\n').find(line => line.startsWith('const KEEP_ORDER_REASONS='));
const actionsStart = script.indexOf('function orderActionLabel(');
const actionsEnd = script.indexOf('function statusTone(');
vm.runInNewContext([escapeLine, reasonsLine, script.slice(actionsStart, actionsEnd), script.slice(phoneStart, phoneEnd), script.slice(start, end)].join('\n'), context);
const value = expression => vm.runInContext(expression, context);

test('stored UTC times are shown in India time', () => {
  assert.equal(context.istDateTime('2026-12-18T08:32:00.927534+00:00'), '18 Dec 2026, 2:02 pm');
  assert.equal(context.istDateTime('2026-12-18T08:32:00Z'), '18 Dec 2026, 2:02 pm');
  assert.equal(context.istDateTime('2026-12-18T08:32:00'), '18 Dec 2026, 2:02 pm', 'no zone means UTC');
  assert.equal(context.istDateTime('2026-09-30T20:00:00+00:00'), '1 Oct 2026, 1:30 am', 'the IST date can be the next day');
});

test('values that are not date-times are left as they are', () => {
  assert.equal(context.istDateTime('2026-12-16'), '2026-12-16', 'a plain date must not shift');
  assert.equal(context.istDateTime(''), '');
  assert.equal(context.istDateTime(undefined), '');
  assert.equal(context.istTime('<b>'), '&lt;b&gt;');
});

test('relative time appears only for today in India', () => {
  const now = new Date('2026-12-18T09:00:00+00:00');
  assert.equal(context.relativeToday('2026-12-18T08:48:00+00:00', now), '12 min ago');
  assert.equal(context.relativeToday('2026-12-18T08:59:40+00:00', now), 'just now');
  assert.equal(context.relativeToday('2026-12-18T05:00:00+00:00', now), '4 hr ago');
  assert.equal(context.relativeToday('2026-12-17T18:00:00+00:00', now), '', '11:30 pm yesterday in India');
  assert.equal(context.relativeToday('2026-12-17T19:00:00+00:00', now), '14 hr ago', '12:30 am today in India');
});

test('the status filter offers every status the server can set, bulk statuses included', () => {
  const server = fs.readFileSync(path.join(__dirname, '../../scripts/termux-admin-server.py'), 'utf8');
  const block = server.slice(server.indexOf('def update_order_status('));
  const transitions = block.slice(block.indexOf('transitions = {'), block.indexOf('if not isinstance(requested, str)'));
  const fromServer = [...new Set([...transitions.matchAll(/"([a-z_]+)"/g)].map(match => match[1]))].sort();
  assert.deepEqual([...value('ORDER_STATUSES')].sort(), fromServer);
  const html = context.orderStatusOptions(['placed', 'payment_test_completed'], 'out_for_delivery');
  for (const status of value('ORDER_BULK_STATUSES')) assert.ok(html.includes('value="' + status + '"'), status);
  assert.ok(html.includes('value="payment_test_completed"'), 'a status only found in the data is still offered');
  assert.match(html, /value="out_for_delivery" selected>out for delivery</);
  assert.equal(html.match(/value="placed"/g).length, 1);
});

test('addresses are shown in title case without mangling numbers or abbreviations', () => {
  assert.equal(context.titleCaseAddress('12, mg road near bus stand'), '12, Mg Road Near Bus Stand');
  assert.equal(context.titleCaseAddress('12, MG ROAD near SBI ATM, McD lane'), '12, MG Road Near SBI ATM, McD Lane');
  assert.equal(context.titleCaseAddress('NEW MOTI NAGAR, MG ROAD'), 'New Moti Nagar, MG Road');
  assert.equal(context.titleCaseAddress('1st floor, b-12, 7A block'), '1st Floor, B-12, 7A Block');
  assert.equal(context.titleCaseAddress('MADHYA PRADESH'), 'Madhya Pradesh');
  assert.equal(context.titleCaseAddress(undefined), '');
});

test('phone numbers get a call link only when they can be dialled', () => {
  assert.match(context.phoneMarkup('9876543210'), /href="tel:\+919876543210"/);
  assert.match(context.phoneMarkup('+91 91234-56780', 'Alt: '), /^<span>Alt: \+91 91234-56780 <a class="call-link" href="tel:\+919123456780"/);
  assert.match(context.phoneMarkup('01234 222333'), /href="tel:01234222333"/);
  assert.equal(context.phoneMarkup('not given'), '<span>not given</span>');
  assert.equal(context.phoneMarkup(''), '<span>-</span>');
});

const replaced = {
  id: 'SD-OLD', status: 'cancelled', paymentStatus: 'transferred', replacedBy: 'SD-NEW',
  cancellationReason: 'Replaced by SD-NEW. Wrong address entered',
  changeHistory: [{ type: 'replaced', at: '2026-12-12T08:00:00+00:00', byName: 'owner', reason: 'Wrong address entered',
    replacedBy: 'SD-NEW', from: { name: 'Asha', street: '4 old street', city: 'neemuch', pincode: '458441' } }],
};

test('a replaced order states the reason once and links to the replacement', () => {
  const card = context.cancellationSummaryMarkup(replaced);
  assert.equal(card.match(/Wrong address entered/g).length, 1);
  assert.equal(card.match(/Replaced by/g).length, 1);
  assert.match(card, /data-action="show-order" data-id="SD-NEW"/);
  assert.match(card, /payment moved, no refund issued/);
});

test('the history keeps who changed what, when, and the earlier address', () => {
  const html = context.orderHistoryMarkup(replaced);
  assert.match(html, /History · previous address/);
  assert.match(html, /12 Dec 2026, 1:30 pm · Replaced by SD-NEW \(owner\): Wrong address entered/);
  assert.match(html, /Previous address: Asha, 4 Old Street, Neemuch, 458441/);
  assert.equal(context.orderHistoryMarkup({ status: 'cancelled', cancellationReason: 'No stock' }), '');
});

test('an open cancellation request stays on the card; a closed one moves to history', () => {
  const open = { status: 'confirmed', cancellationRequest: { status: 'requested', feeDue: 50 } };
  const closed = { status: 'cancelled', cancellationReason: 'Customer changed their mind',
    cancellationRequest: { status: 'completed', feeDue: 50, feePaid: true } };
  assert.equal(context.requestOnCardFace(open), true);
  assert.equal(context.requestOnCardFace(closed), false);
  assert.equal(context.orderHistoryMarkup(open), '');
  assert.match(context.orderHistoryMarkup(closed), /Status: completed · Fee: Rs 50 \(paid\)/);
  assert.match(context.cancellationSummaryMarkup(closed, '<p>fee already collected</p>'), /fee already collected/);
});

test('history text is escaped', () => {
  const html = context.orderHistoryMarkup({ changeHistory: [{ type: 'address_changed', at: '2026-12-12T08:00:00Z', reason: '<img>' }] });
  assert.ok(!html.includes('<img>'));
});

const confirmed = (extra = {}) => ({ id: 'SD-1', status: 'confirmed', paymentStatus: 'pending', paymentMethod: 'cod', address: { name: 'Asha' }, ...extra });

test('a bulk change skips orders that cannot move and says why', () => {
  const records = new Map([
    ['OK', confirmed()],
    ['DONE', confirmed({ status: 'packed' })],
    ['DELIVERED', confirmed({ status: 'delivered' })],
    ['ASKED', confirmed({ cancellationRequest: { status: 'requested' } })],
    ['TEST', confirmed({ isPaymentTestOrder: true })],
  ]);
  const plan = context.planBulkOrders(['OK', 'DONE', 'DELIVERED', 'ASKED', 'TEST', 'GONE'], records, 'packed');
  assert.deepEqual(Array.from(plan.eligible), ['OK']);
  assert.deepEqual(Array.from(plan.skipped, item => item.reason), ['already packed', 'cannot go from delivered to packed',
    'the customer asked to cancel', 'payment test order', 'no longer in the list: refresh and select again']);
});

test('a bulk cancel never includes money that must be refunded', () => {
  const skip = extra => context.bulkSkipReason(confirmed(extra), 'cancelled');
  assert.equal(skip({}), '');
  assert.match(skip({ paymentMethod: 'upi', paymentStatus: 'paid' }), /refund it/);
  assert.match(skip({ paymentMethod: 'cashfree', paymentStatus: 'paid' }), /refund it/);
  assert.match(skip({ codAdvancePaid: true }), /refund it/);
  assert.match(skip({ externalPayment: true, paymentStatus: 'paid' }), /Refund & Cancel/);
  assert.match(skip({ status: 'payment_pending', paymentMethod: 'upi' }), /not refunded/);
  assert.equal(skip({ status: 'payment_pending', paymentMethod: 'cashfree' }), '');
});

test('each confirmation states the order, customer, exact amount and route', () => {
  const lines = (kind, extra) => context.moneySummaryLines(confirmed({ grandTotal: 649, ...extra }), kind).join('\n');
  assert.match(lines('cashfree'), /Order: SD-1\nCustomer: Asha\nRefund amount: Rs 649\nThis refund goes through Cashfree\./);
  assert.match(lines('razorpay', { codAdvancePaid: true, codAdvanceAmount: 50 }), /Rs 50\n.*Razorpay, not Cashfree/);
  assert.match(lines('external', { externalPayment: { amountPaise: 64950 } }), /Rs 649\.50\nNot through Cashfree/);
  assert.match(lines('replace'), /Rs 0\. The Rs 649 already paid moves/);
  assert.match(lines('cancel'), /Rs 0\. Cancelling sends no money back/);
  assert.match(lines('cancel', { codAdvancePaid: true, codAdvanceAmount: 50 }), /Rs 50 COD booking amount is not returned/);
});

test('bulk cancel names the orders whose paid booking amount is kept', () => {
  const records = new Map([
    ['A', { paymentMethod: 'cod', codAdvancePaid: true, paymentStatus: 'pending' }],
    ['B', { paymentMethod: 'cod', codAdvancePaid: false, paymentStatus: 'pending' }],
    ['C', { paymentMethod: 'upi', paymentStatus: 'paid' }],
    ['D', { paymentMethod: 'cod', codAdvancePaid: true, paymentStatus: 'refunded' }]]);
  assert.deepEqual([...context.keptBookingLines(['A', 'B', 'C', 'D'], records)],
    ['The paid COD booking amount is not returned on 1 of these: A']);
  assert.equal(context.keptBookingLines(['B', 'C'], records).length, 0);
});

test('quick chips show each count and mark the active one', () => {
  const html = context.orderChipsMarkup({ needs_tracking: 3, gst_missing: 0 }, 'needs_tracking');
  assert.match(html, /data-quick="needs_tracking" aria-pressed="true">Needs tracking ID <strong>3</);
  assert.match(html, /data-quick="gst_missing" aria-pressed="false">GST missing <strong>0</);
  assert.match(context.orderDateMarkup({ range: 'custom', from: '2026-12-01', to: '' }), /value="2026-12-01"/);
  assert.doesNotMatch(context.orderDateMarkup({ range: 'today', from: '', to: '' }), /type="date"/);
});

test('order dates keep the full stored value on hover and on tap', () => {
  const stored = '2026-12-18T08:32:00.927534+00:00';
  const html = context.orderTimeMarkup(stored, new Date('2027-01-01T00:00:00Z'));
  assert.match(html, /title="2026-12-18T08:32:00\.927534\+00:00"/);
  assert.match(html, /<code>2026-12-18T08:32:00\.927534\+00:00<\/code>/);
  assert.match(html, />18 Dec 2026, 2:02 pm</);
});

test('timeline uses only recorded times and marks the current step', () => {
  const at = day => `2026-12-${day}T04:00:00+00:00`;
  const history = [{ status: 'placed', timestamp: at(10) }, { status: 'confirmed', timestamp: at(11) },
    { status: 'confirmed', timestamp: at(12), note: 'Admin note' }, { status: 'packed', timestamp: at(13) }];
  const steps = structuredClone(context.orderTimeline({ status: 'packed', statusHistory: history }));
  assert.deepEqual(steps.map(s => [s.key, s.state, s.time]), [
    ['placed', 'done', at(10)], ['confirmed', 'done', at(11)], ['preparing', 'skipped', ''],
    ['packed', 'current', at(13)], ['out_for_delivery', 'upcoming', ''], ['delivered', 'upcoming', '']]);
  const none = structuredClone(context.orderTimeline({ status: 'delivered', statusHistory: [] }));
  assert.deepEqual(none.map(s => s.time), ['', '', '', '', '', '']);
  const cancelled = structuredClone(context.orderTimeline({ status: 'cancelled', cancelledAt: at(14), statusHistory: history.slice(0, 2) }));
  assert.deepEqual(cancelled.map(s => [s.key, s.time]), [['placed', at(10)], ['confirmed', at(11)], ['cancelled', at(14)]]);
});

test('a checkout shows one waiting line instead of fulfilment steps', () => {
  const now = new Date('2026-12-19T00:00:00Z');
  const pending = context.orderTimelineMarkup({ status: 'payment_pending', createdAt: '2026-12-18T04:52:00Z' }, now);
  assert.match(pending, /^<p class="order-waiting">Awaiting payment · since <span[^>]*>18 Dec, 10:22 am</);
  assert.doesNotMatch(pending, /order-timeline/);
  const review = context.orderTimelineMarkup({ status: 'payment_review_required', createdAt: '2026-12-18T04:52:00Z',
    statusHistory: [{ status: 'payment_pending', timestamp: '2026-12-18T04:52:00Z' },
      { status: 'payment_review_required', timestamp: '2026-12-18T04:56:00Z' }] }, now);
  assert.match(review, /Payment review required · since <span[^>]*>18 Dec, 10:26 am</);
  const unknown = context.orderTimelineMarkup({ status: 'payment_review_required', createdAt: '2026-12-18T04:52:00Z' }, now);
  assert.equal(unknown, '<p class="order-waiting">Payment review required</p>', 'no recorded review time, no "since"');
});

test('a cancelled order keeps Placed even without history', () => {
  const steps = structuredClone(context.orderTimeline({ status: 'cancelled', cancelledAt: '2026-12-14T04:00:00Z' }));
  assert.deepEqual(steps.map(s => [s.key, s.time]), [['placed', ''], ['cancelled', '2026-12-14T04:00:00Z']]);
});

test('the heading and Placed show the same creation time, with Paid on its own line', () => {
  const order = { status: 'placed', paymentStatus: 'paid', createdAt: '2026-12-18T04:52:00Z',
    paymentVerifiedAt: '2026-12-18T04:56:10Z', statusHistory: [{ status: 'placed', timestamp: '2026-12-18T04:56:10Z' }] };
  assert.equal(context.orderTimeline(order)[0].time, order.createdAt);
  assert.match(context.orderPaidMarkup(order), />Paid 10:26 am</);
  assert.match(context.orderPaidMarkup({ ...order, paymentVerifiedAt: '2026-12-19T04:56:00Z' }), />Paid 19 Dec 2026, 10:26 am</);
  assert.equal(context.orderPaidMarkup({ ...order, paymentVerifiedAt: '2026-12-18T04:52:40Z' }), '', 'same minute');
  assert.equal(context.orderPaidMarkup({ ...order, paymentVerifiedAt: '2026-12-17T04:00:00Z' }), '', 'payment moved from an earlier order');
  assert.equal(context.orderPaidMarkup({ ...order, paymentStatus: 'pending' }), '', 'a COD booking payment is not "Paid"');
  assert.equal(context.orderPaidMarkup({ ...order, paymentMethod: 'cod' }), '', 'a COD booking time is not when the balance was paid');
  assert.equal(context.orderPaidMarkup({ ...order, externalPayment: { amountPaise: 100 } }), '', 'outside payment is stamped with the verification time');
  assert.equal(context.orderPaidMarkup({ ...order, paymentVerifiedAt: undefined }), '', 'never guessed');
  const legacy = { status: 'placed', statusHistory: order.statusHistory };
  assert.equal(context.orderPlacedTime(legacy), '2026-12-18T04:56:10Z');
});

test('one primary step per order, the same for cards and list', () => {
  const step = extra => {
    const found = context.primaryOrderAction(confirmed(extra));
    return found ? [found.action, found.value].filter(Boolean).join(' ') : null;
  };
  assert.equal(step({ status: 'payment_pending', paymentMethod: 'cashfree' }), 'cashfree-payment-check');
  assert.equal(step({ status: 'payment_pending', paymentMethod: 'external_pending' }), 'manual-order-payment');
  assert.equal(step({ status: 'payment_review_required', paymentMethod: 'cashfree', paymentStatus: 'paid' }), 'order-status placed');
  assert.equal(step({ status: 'payment_review_required', paymentMethod: 'cashfree' }), 'cashfree-payment-check');
  assert.equal(step({ status: 'placed' }), 'order-status confirmed');
  assert.equal(step({ status: 'confirmed' }), 'order-status preparing');
  assert.equal(step({ status: 'preparing' }), 'order-status packed');
  assert.equal(step({ status: 'packed', deliveryMethod: 'standard' }), 'order-status out_for_delivery', 'local');
  assert.equal(step({ status: 'packed', deliveryMethod: 'outstation', needsTracking: true }), 'save-tracking-id');
  assert.equal(step({ status: 'packed', deliveryMethod: 'outstation', trackingId: 'D1' }), 'order-status out_for_delivery');
  assert.equal(step({ status: 'out_for_delivery' }), 'order-status delivered');
  assert.equal(step({ status: 'out_for_delivery', needsTracking: true }), 'save-tracking-id');
  assert.equal(step({ status: 'delivered' }), null, 'even with COD still to collect');
  assert.equal(step({ status: 'cancelled' }), null);
  assert.equal(step({ cancellationRequest: { status: 'requested' } }), null);
  assert.equal(step({ status: 'packed', needsTracking: true, cancellationRequest: { status: 'requested' } }), null);
  assert.equal(step({ refundRequest: { status: 'processing' } }), null);
  assert.equal(step({ paymentStatus: 'refunded' }), null);
  assert.equal(step({ isPaymentTestOrder: true }), null);
  assert.deepEqual([...context.orderActions(confirmed({ status: 'preparing' }))], ['packed', 'out_for_delivery', 'cancelled']);
  assert.equal(context.bulkSkipReason(confirmed({ status: 'preparing' }), 'packed'), '');
});

test('the refund button shows the exact amount, not whole rupees', () => {
  const paid = confirmed({ paymentMethod: 'upi', paymentStatus: 'paid', grandTotal: 649.5 });
  assert.match(context.orderActionButton(paid, 'cancelled'), /Refund ₹649\.50 &amp; Cancel</);
  assert.match(context.orderActionButton({ ...paid, grandTotal: 649 }, 'cancelled'), /Refund ₹649 &amp; Cancel</);
});

test('labels skip orders that must not ship and print the COD balance', () => {
  const order = (extra = {}) => ({ id: 'SD-20261218-A1B2C3', status: 'packed', paymentMethod: 'cod', paymentStatus: 'pending',
    grandTotal: 649, codAmountDue: 599, address: { name: 'Asha', phone: '9876543210', street: '12 MG road', city: 'neemuch', pincode: '458441' }, ...extra });
  assert.equal(context.labelSkipReason(order()), '');
  assert.equal(context.labelSkipReason(order({ status: 'cancelled' })), 'cancelled');
  assert.equal(context.labelSkipReason(order({ status: 'delivered' })), 'already delivered');
  assert.equal(context.labelSkipReason(order({ cancellationRequest: { status: 'requested' } })), 'the customer asked to cancel');
  assert.equal(context.labelSkipReason(order({ paymentMethod: 'upi' })), 'payment not confirmed');
  assert.equal(context.labelSkipReason(order({ paymentMethod: 'upi', paymentStatus: 'refunded' })), 'refunded or being refunded');
  const label = context.shippingLabel(order());
  assert.deepEqual([label.codHeading, label.codText, label.pincode, label.address],
    ['Cash on delivery', 'COLLECT \u20b9599', 'PIN 458441', '12 MG Road, Neemuch']);
  const paid = context.shippingLabel(order({ paymentMethod: 'cashfree', paymentStatus: 'paid', trackingId: 'D1' }));
  assert.deepEqual([paid.codHeading, paid.codText, paid.courier], ['Paid', 'Collect nothing', 'Tracking: D1']);
});
test('QR code is made only for text that fits it', () => {
  assert.equal(context.qrModules('SD-20261218-A1B2C3').length, 21);
  assert.equal(context.qrModules('lower case'), null);
  assert.equal(context.qrModules('X'.repeat(21)), null);
});

test('steps before the current one are never shown as still to come', () => {
  const steps = structuredClone(context.orderTimeline({ status: 'out_for_delivery', statusHistory: [{ status: 'placed', timestamp: '2026-12-10T04:00:00Z' }] }));
  assert.deepEqual(steps.map(s => s.state), ['done', 'skipped', 'skipped', 'skipped', 'current', 'upcoming']);
});

test('the Cancel / refund chip and tile exist and open the same list', () => {
  const html = context.orderSummaryMarkup({ counts: { cancel_refund: 2 }, summary: {} }, { quick: 'cancel_refund' });
  assert.match(html, /data-quick="cancel_refund" aria-pressed="true"><strong>2<\/strong><span>Cancel \/ refund</);
  assert.match(context.orderChipsMarkup({ cancel_refund: 2 }, ''), /data-quick="cancel_refund"[^>]*>Cancel \/ refund <strong>2</);
});
