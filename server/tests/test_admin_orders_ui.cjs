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
vm.runInNewContext(escapeLine + '\n' + script.slice(start, end), context);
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

test('order dates keep the full stored value on hover and on tap', () => {
  const stored = '2026-12-18T08:32:00.927534+00:00';
  const html = context.orderTimeMarkup(stored, new Date('2027-01-01T00:00:00Z'));
  assert.match(html, /title="2026-12-18T08:32:00\.927534\+00:00"/);
  assert.match(html, /<code>2026-12-18T08:32:00\.927534\+00:00<\/code>/);
  assert.match(html, />18 Dec 2026, 2:02 pm</);
});
