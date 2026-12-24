let csrfToken = '';
let activeTab = 'orders';
let currentOrders = [];
let outsideDeliveryPage = 1;
let outsideFollowupOnly = false;
let billingMonth = (()=>{const parts=Object.fromEntries(new Intl.DateTimeFormat('en',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit'}).formatToParts(new Date()).map(part=>[part.type,part.value]));return `${parts.year}-${parts.month}`;})();
let externalPaymentMonth = billingMonth;
let currentExternalPaymentReport = null;
let customerPage = 1;
let customerPageSize = 50;
let gstInvoiceReady = false;
const DEFAULT_ORDER_FILTERS = Object.freeze({status:'all', payment:'all', fulfillment:'required', quick:'', range:'all', from:'', to:''}); // 'required' = customer orders
const EVERY_ORDER_FILTERS = Object.freeze({...DEFAULT_ORDER_FILTERS, fulfillment:'all'});
const ORDER_PAGE_SIZES = [25, 50, 100];
let orderFilters = {...DEFAULT_ORDER_FILTERS};
let orderPage = 1;
let orderPageSize = ORDER_PAGE_SIZES[0];
let orderMeta = {pagination:{page:1,pageSize:25,total:0,totalPages:1}, counts:{}, summary:{}, facets:{}};
let orderRequest = 0; // only the newest list request may draw
let orderAllMatching = null; // set when "Select all N matching orders" is on
const ORDER_VIEW_KEY = 'v4yAdminOrderView';
let orderView = (()=>{try{return localStorage.getItem(ORDER_VIEW_KEY)==='list'?'list':'cards';}catch{return 'cards';}})(); // remembered per browser
const expandedOrders = new Set(); // list rows opened to their full card
// Phones only: these two panels start folded so the orders are near the top. Wider screens always show them.
let orderFiltersOpen = false;
let orderChipsOpen = false; // phones only: the quick-filter chips are folded behind a button
let externalReportOpen = false;
let currentShopProducts = [];
let shopProductStores = [];
let shopProductFilter = 'all';
let shopProductPagination = {page:1,pageSize:25,total:0,totalPages:1,globalTotal:0,filters:{shops:[],statuses:[],categories:[]}};
let currentVendors = [];
let inventoryShops = [];
const bulkSelection = new Set();
let adminFilters = {
  vendors:{status:'all',category:'all',gst:'all'},
  'shop-products':{status:'all',category:'all'},
  'shop-product-requests':{status:'all',action:'all'},
  'outside-delivery':{status:'all'},
  'customer-requests':{status:'all'},
  inventory:{stock:'all',category:'all',department:'all',shop:'all',brand:'all'},
  customers:{status:'all'},
  'payment-alerts':{status:'all',type:'all'},
  audit:{result:'all',target:'all',action:'all'},
};

const byId = id => document.getElementById(id);
const escapeText = value => String(value ?? '').replace(/[&<>"']/g, character => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[character]));
const inventoryImageUrl = value => {
  if (typeof value !== 'string' || !value.trim()) return null;
  try {
    const url = new URL(value, location.origin);
    if (url.protocol === 'https:' && !/\.html?$/i.test(url.pathname)) return url.href;
    if (url.origin === location.origin && url.pathname.startsWith('/media/product-images/')) return url.href;
    return null;
  } catch { return null; }
};
const inventoryThumbnail = item => {
  const candidates = [...new Set([...(Array.isArray(item.imageUrls)?item.imageUrls:[]), item.imageUrl].map(inventoryImageUrl).filter(Boolean))];
  const source = candidates[0];
  const name = escapeText(item.productName || item.name || 'Product');
  const encodedSources = escapeText(encodeURIComponent(JSON.stringify(candidates)));
  return source
    ? `<img class="inventory-thumbnail" data-sources="${encodedSources}" data-index="0" src="${escapeText(source)}" alt="${name}" width="48" height="48" loading="lazy" referrerpolicy="no-referrer">`
    : '<span class="inventory-thumbnail-fallback" role="img" aria-label="Product image unavailable">No image</span>';
};

// ADMIN-DISPLAY-HELPERS-START (display only; server/tests/test_admin_orders_ui.cjs runs this block on its own)
const IST_ZONE='Asia/Kolkata';
const istFormat=new Intl.DateTimeFormat('en-US',{timeZone:IST_ZONE,year:'numeric',month:'short',day:'numeric',hour:'numeric',minute:'2-digit',hour12:true});
const istParts=date=>Object.fromEntries(istFormat.formatToParts(date).map(part=>[part.type,part.value]));
// Stored times are UTC ISO strings. A value without a zone is read as UTC; anything else is left alone.
function parseStoredTime(value){
  const text=typeof value==='string'?value.trim():'';
  if(!/^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(text))return null;
  const zoned=/(Z|[+-]\d{2}:?\d{2})$/i.test(text)?text:text+'Z';
  const date=new Date(zoned.replace(' ','T').replace(/(\.\d{3})\d+/,'$1'));
  return Number.isNaN(date.getTime())?null:date;
}
function istDateTime(value){
  const date=parseStoredTime(value);
  if(!date)return String(value??'');
  const p=istParts(date);
  return `${p.day} ${p.month} ${p.year}, ${p.hour}:${p.minute} ${p.dayPeriod.toLowerCase()}`;
}
// "12 min ago" for times on today's IST date; empty for any other day.
function relativeToday(value,now=new Date()){
  const date=parseStoredTime(value);
  if(!date)return '';
  const day=instant=>{const p=istParts(instant);return `${p.year}-${p.month}-${p.day}`;};
  if(day(date)!==day(now))return '';
  const minutes=Math.floor((now.getTime()-date.getTime())/60000);
  if(minutes<1)return 'just now';
  return minutes<60?`${minutes} min ago`:`${Math.floor(minutes/60)} hr ago`;
}
// IST text with the stored ISO value on hover.
function istTime(value){
  if(!parseStoredTime(value))return escapeText(value??'');
  return `<time datetime="${escapeText(value)}" title="${escapeText(value)}">${escapeText(istDateTime(value))}</time>`;
}
// Order dates can also be tapped (phones have no hover) to show the stored ISO value.
function orderTimeMarkup(value,now=new Date()){
  if(!parseStoredTime(value))return escapeText(value??'');
  const ago=relativeToday(value,now);
  return `<details class="when"><summary title="${escapeText(value)}">${escapeText(istDateTime(value))}${ago?` · ${escapeText(ago)}`:''}</summary><code>${escapeText(value)}</code></details>`;
}
// The statuses an order can be moved to in bulk, and every status the filter offers. One list, so they cannot drift.
const ORDER_BULK_STATUSES=['confirmed','preparing','packed','out_for_delivery','delivered','cancelled'];
const ORDER_STATUSES=['payment_pending','payment_review_required','placed',...ORDER_BULK_STATUSES];
// All statuses in workflow order, followed by any other status the loaded orders carry.
function orderStatusOptions(found,selected){
  const values=['all',...ORDER_STATUSES,...Array.from(new Set(found.filter(status=>status&&!ORDER_STATUSES.includes(status)))).sort()];
  return values.map(value=>`<option value="${escapeText(value)}"${value===selected?' selected':''}>${value==='all'?'All':escapeText(value.replaceAll('_',' '))}</option>`).join('');
}
// Title case for showing an address. The stored address is never changed.
const ADDRESS_ACRONYMS=new Set(['II','III','IV','MG','NH','SBI','ATM','PNB','HDFC','ICICI','BSNL','LIG','MIG','HIG','EWS','CRPF']);
function titleCaseAddress(value){
  const text=String(value??'');
  const shouting=!/[a-z]/.test(text);
  return text.replace(/[A-Za-z0-9']+/g,word=>{
    if(/[0-9]/.test(word))return word;
    const upper=word===word.toUpperCase();
    if(upper&&(ADDRESS_ACRONYMS.has(word)||(!shouting&&word.length<4)))return word;
    if(!upper&&word!==word.toLowerCase())return word;
    return word.charAt(0).toUpperCase()+word.slice(1).toLowerCase();
  });
}
// The number as typed, with a tap-to-call link when it can be dialled.
function phoneMarkup(value,prefix=''){
  const text=String(value??'').trim();
  const known=normalizeWhatsAppPhone(text);
  const dial=known?'+'+known:(/^\+?[\d\s().-]{6,20}$/.test(text)?text.replace(/[^\d+]/g,''):'');
  const link=dial?` <a class="call-link" href="tel:${escapeText(dial)}" aria-label="Call ${escapeText(text)}">Call</a>`:'';
  return `<span>${escapeText(prefix)}${escapeText(text||'-')}${link}</span>`;
}
// Cancelled and replaced orders: the reason is shown once; earlier details sit in a History section.
function cancellationReasonText(order){
  const reason=String(order.cancellationReason||'');
  const prefix=order.replacedBy?`Replaced by ${order.replacedBy}. `:'';
  return prefix&&reason.startsWith(prefix)?reason.slice(prefix.length):reason;
}
function orderLinkMarkup(id){return `<button type="button" class="link-button" data-action="show-order" data-id="${escapeText(id)}">${escapeText(id)}</button>`;}
// A closed request on a cancelled order is history; an open one always stays on the card with its buttons.
function requestOnCardFace(order){return order.status!=='cancelled'||order.cancellationRequest?.status==='requested';}
function cancellationSummaryMarkup(order,feeReminder=''){
  const reason=cancellationReasonText(order);
  const replaced=order.replacedBy?`<span>Replaced by ${orderLinkMarkup(order.replacedBy)}${order.paymentStatus==='transferred'?' · payment moved, no refund issued':''}</span>`:'';
  const moved=order.paymentTransferredFrom?`<p class="muted">Replacement for ${orderLinkMarkup(order.paymentTransferredFrom)} · payment moved from that order</p>`:'';
  if(!reason&&!replaced&&!feeReminder)return moved;
  return `<div class="order-cancellation"><strong>${reason?'Cancellation reason':'Cancellation'}</strong>${reason?`<span>${escapeText(reason)}</span>`:''}${replaced}${feeReminder}</div>${moved}`;
}
function previousAddressText(from){
  return [from.name,from.phone,titleCaseAddress(from.street),titleCaseAddress(from.city),titleCaseAddress(from.state),from.pincode].filter(Boolean).join(', ');
}
function historyEntryText(entry){
  const by=entry.byName||'administrator';
  const reason=entry.reason||'-';
  const closed=entry.closedCancellationRequest||entry.withdrawnCancellationRequest;
  const lines={
    address_changed:`Address changed by ${by}: ${reason}`,
    product_changed:`Product changed by ${by}: ${entry.itemFrom?.productName||'-'} to ${entry.itemTo?.productName||'-'} · ${reason}`,
    replaced:`Replaced by ${entry.replacedBy} (${by}): ${reason}`,
    replacement_of:`Created as the replacement for ${entry.paymentTransferredFrom} (${by}): ${reason}`,
    cancellation_request_closed:`Cancellation request ${closed?.status==='rejected'?'rejected':'withdrawn'} by ${by}`,
  };
  const parts=[lines[entry.type]||`Changed by ${by}: ${reason}`];
  if(closed){
    if(entry.type!=='cancellation_request_closed')parts.push('The open cancellation request was closed');
    const why=KEEP_ORDER_REASONS[closed.resolutionReason];
    if(why)parts.push(why);
    if(closed.resolutionNote)parts.push(`Note: ${closed.resolutionNote}`);
    if(Number(closed.feeDue||0)>0&&closed.feePaid===true)parts.push(`Rs ${closed.feeDue} cancellation fee was collected`);
  }
  if(entry.from)parts.push(`Previous address: ${previousAddressText(entry.from)}`);
  return `${istDateTime(entry.at)} · ${parts.join(' · ')}`;
}
function orderHistoryMarkup(order){
  const changes=Array.isArray(order.changeHistory)?order.changeHistory:[];
  const rows=changes.map(historyEntryText);
  const request=order.cancellationRequest;
  if(request&&!requestOnCardFace(order)){
    const fee=Number(request.feeDue||0);
    rows.push(`${request.requestedAt?istDateTime(request.requestedAt)+' · ':''}Customer asked to cancel · Status: ${request.status||'-'} · Fee: Rs ${fee}${fee>0?` (${request.feePaid===true?'paid':'due'})`:''}`);
  }
  if(!rows.length)return '';
  const moved=changes.some(entry=>entry.from);
  return `<details class="order-history"><summary>History${moved?' · previous address':''}</summary><ul>${rows.map(row=>`<li>${escapeText(row)}</li>`).join('')}</ul></details>`;
}
// One-tap filters. Each count is for all customer orders, so it matches the list the chip opens.
const ORDER_QUICK_FILTERS=[['needs_tracking','Needs tracking ID'],['shipped','Shipped, not delivered'],['awaiting_payment','Awaiting payment'],['payment_review','Payment review'],['cancel_refund','Cancel / refund'],['to_confirm','To confirm'],['to_pack','To pack'],['cod_to_collect','COD to collect'],['balance_pending','Balance pending'],['return_due','To return'],['gst_missing','GST missing'],['no_supplier_bill','No supplier bill']];
const ORDER_DATE_RANGES=[['all','All dates'],['today','Today'],['yesterday','Yesterday'],['last7','Last 7 days'],['month','This month'],['custom','Custom']];
function orderChipsMarkup(counts,active){
  const chips=ORDER_QUICK_FILTERS.filter(([key])=>key!=='no_supplier_bill'||counts?.[key]!==undefined).map(([key,label])=>`<button type="button" class="order-chip" data-action="order-quick" data-quick="${key}" aria-pressed="${active===key}">${escapeText(label)} <strong>${escapeText(counts?.[key]??0)}</strong></button>`);
  return `<div class="order-chips" role="group" aria-label="Quick filters">${chips.join('')}</div>`;
}
function orderDateMarkup(filters){
  const options=ORDER_DATE_RANGES.map(([value,label])=>`<option value="${value}"${filters.range===value?' selected':''}>${label}</option>`).join('');
  const custom=filters.range==='custom'?`<label>From<input type="date" data-order-filter="from" value="${escapeText(filters.from)}"></label><label>To<input type="date" data-order-filter="to" value="${escapeText(filters.to)}"></label>`:'';
  return `<label>Date<select data-order-filter="range">${options}</select></label>${custom}`;
}
function orderSummaryMarkup(meta,filters){
  const counts=meta.counts||{},summary=meta.summary||{};
  const tile=(label,value,data,pressed)=>`<button type="button" class="order-tile" ${data} aria-pressed="${pressed}"><strong>${escapeText(value)}</strong><span>${escapeText(label)}</span></button>`;
  const quick=(label,key,value=counts[key]??0)=>tile(label,value,`data-action="order-quick" data-quick="${key}"`,filters.quick===key);
  return `<div class="order-summary" role="group" aria-label="Order summary">${quick("Today's orders",'today_orders',summary.today??0)}${quick('Payment review','payment_review')}${quick('Cancel / refund','cancel_refund')}${quick('To confirm','to_confirm')}${quick('To pack','to_pack')}${quick('Needs tracking ID','needs_tracking')}${quick('Out for delivery','shipped')}${quick('COD to collect','cod_to_collect',`₹${Number(summary.codTotal||0).toLocaleString('en-IN')}`)}</div>`;
}
// Whether a seller bill is uploaded for this order in Month-end Bills.
function supplierBillBadge(state){
  if(state==='linked')return '<span class="status-badge tone-green">Bill linked</span>';
  return state==='missing'?'<span class="status-badge tone-slate">No bill</span>':'';
}
// Placed is when the order was created; the recorded history stands in for an older record without that.
function orderPlacedTime(order){
  return order.createdAt||(Array.isArray(order.statusHistory)?order.statusHistory:[]).find(item=>item?.status==='placed'&&item.timestamp)?.timestamp||'';
}
// Payment recorded after the order was created, such as a checkout paid a few minutes later.
function orderPaidMarkup(order){
  if(!['paid','refunded','partially_refunded','transferred'].includes(order.paymentStatus))return '';
  // A COD order's recorded payment may be only the booking amount, and a payment made outside the website is
  // stamped with when it was verified, so neither says when the customer paid.
  if(order.paymentMethod==='cod'||order.externalPayment)return '';
  const value=order.paymentVerifiedAt||order.paidAt,paid=parseStoredTime(value),placed=parseStoredTime(orderPlacedTime(order));
  if(!paid||!placed||Math.floor(paid.getTime()/60000)<=Math.floor(placed.getTime()/60000))return '';
  const p=istParts(paid),q=istParts(placed),sameDay=p.day===q.day&&p.month===q.month&&p.year===q.year;
  const text=sameDay?`${p.hour}:${p.minute} ${p.dayPeriod.toLowerCase()}`:istDateTime(value);
  return `<span class="muted order-paid" title="${escapeText(value)}">Paid ${escapeText(text)}</span>`;
}
// Where an order is, with the times its history recorded. A time is never guessed: a step the order has
// passed without one (or the branch it did not take, Preparing or Packed) shows a dash.
const TIMELINE_STEPS=[['placed','Placed'],['confirmed','Confirmed'],['preparing','Preparing'],['packed','Packed'],['out_for_delivery','Out for delivery'],['delivered','Delivered']];
function orderTimeline(order){
  const times={};
  for(const entry of Array.isArray(order.statusHistory)?order.statusHistory:[]){
    // The first entry for a status is when it was reached; later notes repeat the current status.
    if(entry?.status&&entry.timestamp&&!times[entry.status]&&!String(entry.note||'').startsWith('Customer cancellation requested'))times[entry.status]=entry.timestamp;
  }
  if(order.createdAt)times.placed=order.createdAt; // the same moment the card heading shows
  const current=TIMELINE_STEPS.findIndex(([key])=>key===order.status);
  const reached=TIMELINE_STEPS.reduce((last,[key],index)=>times[key]&&index>last?index:last,current);
  const steps=TIMELINE_STEPS.map(([key,label],index)=>({key,label,time:times[key]||'',
    state:key===order.status?'current':times[key]?'done':index<reached?'skipped':'upcoming'}));
  if(order.status!=='cancelled')return steps;
  // A cancelled order keeps Placed and the steps its history shows it reached.
  return [...steps.filter(step=>step.key==='placed'||step.time),{key:'cancelled',label:'Cancelled',time:times.cancelled||order.cancelledAt||'',state:'cancelled'}];
}
function shortIstTime(value,now=new Date()){
  const date=parseStoredTime(value);
  if(!date)return '';
  const p=istParts(date),year=p.year===istParts(now).year?'':` ${p.year}`;
  return `${p.day} ${p.month}${year}, ${p.hour}:${p.minute} ${p.dayPeriod.toLowerCase()}`;
}
// A checkout that is not an order yet has no fulfilment steps: one line says what it is waiting for.
function orderWaiting(order){
  if(order.status==='payment_pending')return {label:'Awaiting payment',since:orderPlacedTime(order)};
  if(order.status!=='payment_review_required')return null;
  // Only a recorded review time is shown; when review started is never guessed.
  const entry=(Array.isArray(order.statusHistory)?order.statusHistory:[]).find(item=>item?.status===order.status&&item.timestamp);
  return {label:'Payment review required',since:entry?.timestamp||''};
}
function orderTimelineMarkup(order,now=new Date()){
  const waiting=orderWaiting(order);
  if(waiting){
    const since=waiting.since?` · since <span title="${escapeText(waiting.since)}">${escapeText(shortIstTime(waiting.since,now))}</span>`:'';
    return `<p class="order-waiting">${escapeText(waiting.label)}${since}</p>`;
  }
  const steps=orderTimeline(order).map(step=>`<li class="step-${step.state}"${step.state==='current'?' aria-current="step"':''}><strong>${escapeText(step.label)}</strong><span${step.time?` title="${escapeText(step.time)}"`:''}>${step.time?escapeText(shortIstTime(step.time,now)):'—'}</span></li>`);
  return `<ol class="order-timeline" aria-label="Order progress">${steps.join('')}</ol>`;
}
// What a destructive action does with the money, repeated in its confirmation. Display only.
function rupeesText(value){
  const amount=Number(value||0);
  return Number.isFinite(amount)?(Number.isInteger(amount)?String(amount):amount.toFixed(2)):String(value);
}
function moneySummaryLines(order,kind){
  const lines=[`Order: ${order.id}`,`Customer: ${order.address?.name||'-'}`];
  if(kind==='razorpay'){
    const advance=order.paymentMethod==='cod'&&order.codAdvancePaid===true;
    lines.push(`Refund amount: Rs ${rupeesText(advance?order.codAdvanceAmount:order.grandTotal)}`,'This refund goes through Razorpay, not Cashfree.');
  }else if(kind==='cashfree'){
    lines.push(`Refund amount: Rs ${rupeesText(order.paymentSummary?Number(order.paymentSummary.chargedPaise)/100:order.grandTotal)}`,'This refund goes through Cashfree.');
  }else if(kind==='external'){
    lines.push(`Refund amount: Rs ${rupeesText(Number(order.paymentSummary?.paidPaise??order.externalPayment?.amountPaise??0)/100)}`,'Not through Cashfree: you return this money yourself.');
  }else if(kind==='replace'){
    lines.push(`Refund amount: Rs 0. The Rs ${rupeesText(order.grandTotal)} already paid moves to the new order.`,'Nothing is sent through Cashfree.');
  }else{
    lines.push('Refund amount: Rs 0. Cancelling sends no money back.','Nothing goes through Cashfree.');
    if(order.paymentStatus==='refunded')lines.push('This payment is already recorded as refunded.');
    else if(order.paymentMethod==='cod'&&order.codAdvancePaid===true)lines.push(`The Rs ${rupeesText(order.codAdvanceAmount)} COD booking amount is not returned.`);
  }
  return lines;
}
const noteField=lines=>({type:'note',lines});
// Why a selected order is left out of a bulk change; '' when it can be sent. The server still decides.
function bulkSkipReason(order,target){
  const words=value=>String(value||'').replaceAll('_',' ');
  if(!order)return 'no longer in the list: refresh and select again';
  if(order.isPaymentTestOrder===true||order.fulfillmentRequired===false)return 'payment test order';
  if(order.status===target)return `already ${words(target)}`;
  const owingPaise=Number(order.paymentSummary?.pendingPaise??order.pendingPaise??0);
  if(['out_for_delivery','delivered'].includes(target)&&owingPaise>0)return `Rs ${rupeesText(owingPaise/100)} pending: change it on its own card to confirm`;
  if(target==='cancelled'){
    if(order.externalPayment)return 'paid outside the website: use Refund & Cancel on the order';
    if(isPaidOnlineOrder(order)||isRefundableCodAdvance(order)||(order.paymentMethod==='cashfree'&&order.paymentStatus==='paid'))return 'money was received: refund it from the order';
    if(['upi','card'].includes(order.paymentMethod)&&order.paymentStatus!=='refunded')return 'online payment not refunded';
    // An unfinished checkout has no button on its card, but the server does allow cancelling it.
    if(order.status==='payment_pending')return '';
  }
  if(orderActions(order).includes(target))return '';
  if(order.cancellationRequest?.status==='requested')return 'the customer asked to cancel';
  return `cannot go from ${words(order.status)} to ${words(target)}`;
}
// Cancelling keeps a COD booking amount that was already paid; name the orders it applies to.
function keptBookingLines(ids,records){
  const kept=ids.filter(id=>{const order=records.get(id);return order?.paymentMethod==='cod'&&order.codAdvancePaid===true&&order.paymentStatus!=='refunded';});
  return kept.length?[`The paid COD booking amount is not returned on ${kept.length} of these: ${kept.join(', ')}`]:[];
}
function planBulkOrders(ids,records,target){
  const eligible=[],skipped=[];
  for(const id of ids){const reason=bulkSkipReason(records.get(id),target);if(reason)skipped.push({id,reason});else eligible.push(id);}
  return {eligible,skipped};
}
// QR code for an order reference: version 1 (21x21), error correction M, alphanumeric, mask 0, up to 20 characters.
const QR_ALPHABET='0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:';
function qrModules(text){
  const value=String(text??'');
  if(!value||value.length>20||[...value].some(character=>!QR_ALPHABET.includes(character)))return null;
  const bits=[];const push=(number,length)=>{for(let i=length-1;i>=0;i--)bits.push((number>>>i)&1);};
  push(2,4);push(value.length,9);
  for(let i=0;i<value.length;i+=2){
    const first=QR_ALPHABET.indexOf(value[i]);
    if(i+1<value.length)push(first*45+QR_ALPHABET.indexOf(value[i+1]),11);else push(first,6);
  }
  push(0,Math.min(4,128-bits.length));
  while(bits.length%8)bits.push(0);
  const data=[];for(let i=0;i<bits.length;i+=8)data.push(parseInt(bits.slice(i,i+8).join(''),2));
  for(let pad=0;data.length<16;pad++)data.push(pad%2?0x11:0xEC);
  // Reed-Solomon over GF(256): 10 check bytes
  const multiply=(x,y)=>{let z=0;for(let i=7;i>=0;i--){z=(z<<1)^((z>>>7)*0x11D);z^=((y>>>i)&1)*x;}return z;};
  const divisor=Array(10).fill(0);divisor[9]=1;
  for(let i=0,root=1;i<10;i++,root=multiply(root,2))for(let j=0;j<10;j++){divisor[j]=multiply(divisor[j],root);if(j<9)divisor[j]^=divisor[j+1];}
  const check=Array(10).fill(0);
  for(const byte of data){const factor=byte^check.shift();check.push(0);divisor.forEach((coefficient,i)=>{check[i]^=multiply(coefficient,factor);});}
  const words=[...data,...check];
  const size=21,dark=Array.from({length:size},()=>Array(size).fill(false)),fixed=Array.from({length:size},()=>Array(size).fill(false));
  const set=(x,y,on)=>{dark[y][x]=on;fixed[y][x]=true;};
  for(let i=0;i<size;i++){set(6,i,i%2===0);set(i,6,i%2===0);}
  for(const [cx,cy] of [[3,3],[17,3],[3,17]])for(let dy=-4;dy<=4;dy++)for(let dx=-4;dx<=4;dx++){
    const x=cx+dx,y=cy+dy,ring=Math.max(Math.abs(dx),Math.abs(dy));
    if(x>=0&&x<size&&y>=0&&y<size)set(x,y,ring!==2&&ring!==4);
  }
  const format=i=>((0x5412>>>i)&1)===1; // level M, mask 0
  for(let i=0;i<6;i++)set(8,i,format(i));
  set(8,7,format(6));set(8,8,format(7));set(7,8,format(8));
  for(let i=9;i<15;i++)set(14-i,8,format(i));
  for(let i=0;i<8;i++)set(size-1-i,8,format(i));
  for(let i=8;i<15;i++)set(8,size-15+i,format(i));
  set(8,size-8,true);
  let index=0;
  for(let right=size-1;right>=1;right-=2){
    if(right===6)right=5;
    for(let step=0;step<size;step++)for(let side=0;side<2;side++){
      const x=right-side,y=((right+1)&2)===0?size-1-step:step;
      if(fixed[y][x])continue;
      const on=index<words.length*8&&((words[index>>>3]>>>(7-(index&7)))&1)===1;
      index++;
      dark[y][x]=on!==((x+y)%2===0);
    }
  }
  return dark;
}
function qrSvg(text){
  const modules=qrModules(text);
  if(!modules)return '';
  let path='';
  modules.forEach((row,y)=>row.forEach((on,x)=>{if(on)path+=`M${x} ${y}h1v1h-1z`;}));
  return `<svg class="label-qr" viewBox="-4 -4 29 29" shape-rendering="crispEdges" role="img" aria-label="QR code for ${escapeText(text)}"><path d="${path}" fill="#000"/></svg>`;
}
// Why an order gets no shipping label; '' when one can be printed.
function labelSkipReason(order){
  if(!order)return 'no longer in the list';
  if(order.isPaymentTestOrder===true||order.fulfillmentRequired===false)return 'payment test order';
  if(order.status==='cancelled')return 'cancelled';
  if(order.status==='delivered')return 'already delivered';
  if(order.cancellationRequest?.status==='requested')return 'the customer asked to cancel';
  if(order.paymentStatus==='refunded'||['submitting','submitted','processing','uncertain'].includes(order.refundRequest?.status))return 'refunded or being refunded';
  const settled=order.paymentStatus==='paid'||(order.paymentMethod==='cod'&&order.paymentStatus==='pending');
  return settled&&!['payment_pending','payment_review_required'].includes(order.status)?'':'payment not confirmed';
}
// What is printed. The amount to collect is the same figure as the card's "Collect COD Balance" button.
function shippingLabel(order){
  const address=order.address||{};
  const cod=order.paymentMethod==='cod'&&order.paymentStatus==='pending';
  const pending=Number(order.paymentSummary?.pendingPaise||0);
  const tracking=String(order.trackingId||'').trim();
  return {
    ref:String(order.id),
    name:String(address.name||'Name missing'),
    phone:[address.phone,address.alternatePhone].filter(Boolean).join(' / ')||'Phone missing',
    address:[address.street,address.city,address.state].map(part=>titleCaseAddress(String(part||'').trim())).filter(Boolean).join(', ')||'Address missing',
    pincode:String(address.pincode||'').trim()?`PIN ${String(address.pincode).trim()}`:'PIN missing',
    codHeading:cod?'Cash on delivery':pending>0?'Balance pending':'Paid',
    codText:cod?`COLLECT ₹${rupeesText(order.codAmountDue||order.grandTotal)}`:pending>0?`PENDING ₹${rupeesText(pending/100)}`:'Collect nothing',
    courier:tracking?`Tracking: ${tracking}`:order.deliveryMethod==='outstation'?'Courier: no tracking ID yet':'Local delivery',
  };
}
// ADMIN-DISPLAY-HELPERS-END

// Private-admin click-to-chat only. No automatic messaging or third-party SDK.
function normalizeWhatsAppPhone(value) {
  if (typeof value !== 'string' && typeof value !== 'number') return null;
  const input = String(value).trim();
  if (!input || input.length > 40 || !/^[+\d\s().-]+$/.test(input)) return null;
  let phone = input.replace(/[\s().-]/g, '');
  const international = phone.startsWith('+') || phone.startsWith('00');
  if (phone.startsWith('+')) phone = phone.slice(1);
  else if (phone.startsWith('00')) phone = phone.slice(2);
  if (!/^\d+$/.test(phone)) return null;
  if (!international) {
    if (/^0[6-9]\d{9}$/.test(phone)) phone = phone.slice(1);
    if (/^[6-9]\d{9}$/.test(phone)) phone = '91' + phone;
    else if (!/^91[6-9]\d{9}$/.test(phone)) return null;
  }
  if (!/^[1-9]\d{7,14}$/.test(phone)) return null;
  if (phone.startsWith('91') && !/^91[6-9]\d{9}$/.test(phone)) return null;
  return phone;
}

function whatsAppContact(phone, label = 'WhatsApp Customer') {
  const number = normalizeWhatsAppPhone(phone);
  if (!number) return '<span class="whatsapp-unavailable muted" title="A valid mobile number is required to open WhatsApp">WhatsApp unavailable</span>';
  const safeLabel = escapeText(label);
  // Deliberately omit message text: addresses, order/payment details and admin
  // session data must not be embedded in an external link.
  return `<a class="whatsapp-contact" href="https://wa.me/${number}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer" aria-label="${safeLabel} (opens in a new tab)"><svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><path d="M21 11.5a8.5 8.5 0 0 1-12.7 7.4L3 21l1.8-5.3A8.5 8.5 0 1 1 21 11.5Z"/><path d="M8 7.5c0 4 3 7 7 7l1-2-2-1-1 1c-1.5-.5-2.5-1.5-3-3l1-1-1-2Z"/></svg>${safeLabel}</a>`;
}

async function api(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body) headers.set('Content-Type', 'application/json');
  if (!['GET', 'HEAD'].includes((options.method || 'GET').toUpperCase()) && csrfToken) headers.set('X-CSRF-Token', csrfToken);
  const response = await fetch(path, {...options, headers, credentials:'include'});
  const payload = await response.json().catch(() => ({error:'Invalid local service response.'}));
  if (!response.ok) throw new Error(payload.error || 'Administrator request failed.');
  return payload;
}

function showLogin() { byId('login-view').hidden = false; byId('app-view').hidden = true; csrfToken = ''; }
function showApp(admin) { byId('login-view').hidden = true; byId('app-view').hidden = false; byId('admin-name').textContent = admin.username; loadTab(activeTab); }
function error(message, target='app-error') { byId(target).textContent = message || ''; }

byId('password-form').addEventListener('submit', async event => {
  event.preventDefault(); error('', 'auth-error');
  try {
    await api('/api/admin/login', {method:'POST', body:JSON.stringify({username:byId('username').value,password:byId('password').value})});
    byId('password-form').hidden = true; byId('totp-form').hidden = false; byId('totp').focus();
  } catch (cause) { error(cause.message, 'auth-error'); }
});

byId('totp-form').addEventListener('submit', async event => {
  event.preventDefault(); error('', 'auth-error');
  try { const result=await api('/api/admin/totp',{method:'POST',body:JSON.stringify({code:byId('totp').value})}); csrfToken=result.csrfToken; showApp(result.admin); }
  catch (cause) { error(cause.message, 'auth-error'); }
});

byId('logout').addEventListener('click', async () => { try { await api('/api/admin/logout',{method:'POST',body:'{}'}); } finally { location.reload(); } });
byId('tabs').addEventListener('click', event => {
  const button=event.target.closest('[data-tab]'); if(!button)return;
  activeTab=button.dataset.tab;
  document.querySelectorAll('[data-tab]').forEach(item=>{item.classList.toggle('active',item===button);item===button?item.setAttribute('aria-current','page'):item.removeAttribute('aria-current');});
  setNavOpen(false);loadTab(activeTab);
});
// Narrow screens: the section list is a drawer. Wide screens show it as a sidebar and never open or close it.
function setNavOpen(open){
  const wasOpen=document.body.classList.contains('nav-open');
  document.body.classList.toggle('nav-open',open);
  byId('nav-toggle').setAttribute('aria-expanded',String(open));
  byId('nav-backdrop').hidden=!open;
  if(open)byId('tabs').querySelector('.active')?.focus();
  else if(wasOpen)byId('nav-toggle').focus({preventScroll:true});
}
byId('nav-toggle').addEventListener('click',()=>setNavOpen(true));
byId('nav-backdrop').addEventListener('click',()=>setNavOpen(false));
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&document.body.classList.contains('nav-open'))setNavOpen(false);});
// Orders are searched as you type; other sections still wait for the Search button.
let searchTimer=0;
byId('search').addEventListener('input',()=>{
  clearTimeout(searchTimer);
  if(activeTab!=='orders')return;
  searchTimer=setTimeout(()=>{
    if(activeTab!=='orders')return;
    orderPage=1;
    reloadOrders().then(()=>{if(byId('content').getBoundingClientRect().top<0)byId('content').scrollIntoView();}).catch(cause=>error(cause.message));
  },300);
});
byId('search-form').addEventListener('submit', event => {
  event.preventDefault();clearTimeout(searchTimer);if(activeTab==='orders')orderPage=1;if(activeTab==='shop-products')shopProductPagination.page=1;if(activeTab==='customers')customerPage=1;loadTab(activeTab);
});
byId('content').addEventListener('error', event => { const image=event.target.closest?.('.inventory-thumbnail'); if(!image)return; let sources=[]; try{sources=JSON.parse(decodeURIComponent(image.dataset.sources||''));}catch{} const next=Number(image.dataset.index||0)+1; if(next<sources.length){image.dataset.index=String(next);image.src=sources[next];return;} const fallback=document.createElement('span'); fallback.className='inventory-thumbnail-fallback'; fallback.setAttribute('role','img'); fallback.setAttribute('aria-label','Product image unavailable'); fallback.textContent='No image'; image.replaceWith(fallback); }, true);
byId('content').addEventListener('change', event => {
  const billingControl=event.target.closest('[data-billing-month]');
  if(billingControl){billingMonth=billingControl.value;loadTab('billing-audit');return;}
  const externalMonth=event.target.closest('[data-external-payment-month]');
  if(externalMonth){externalPaymentMonth=externalMonth.value;loadTab('orders');return;}
  const orderControl=event.target.closest('[data-order-filter]');
  if(orderControl){
    // Typing a year gives 0002, 0020, ... first; redrawing then would take the cursor away mid-number.
    if(orderControl.type==='date'&&orderControl.value&&orderControl.value<'2000')return;
    orderFilters[orderControl.dataset.orderFilter]=orderControl.value;orderPage=1;reloadOrders().catch(cause=>error(cause.message));return;}
  const orderSizeControl=event.target.closest('[data-order-page-size]');
  if(orderSizeControl){orderPageSize=Number(orderSizeControl.value);orderPage=1;reloadOrders().catch(cause=>error(cause.message));return;}
  const shopControl=event.target.closest('[data-shop-product-filter]');
  if(shopControl){shopProductFilter=shopControl.value;shopProductPagination.page=1;loadTab(activeTab);return;}
  const customerSizeControl=event.target.closest('[data-customer-page-size]');
  if(customerSizeControl){customerPageSize=Number(customerSizeControl.value);customerPage=1;loadTab('customers');return;}
  const adminControl=event.target.closest('[data-admin-filter]');
  if(adminControl){adminFilters[activeTab][adminControl.dataset.adminFilter]=adminControl.value;if(activeTab==='shop-products')shopProductPagination.page=1;if(activeTab==='customers')customerPage=1;loadTab(activeTab);return;}
  const pageSizeControl=event.target.closest('[data-shop-products-page-size]');
  if(pageSizeControl){shopProductPagination.pageSize=Number(pageSizeControl.value);shopProductPagination.page=1;loadTab('shop-products');return;}
  const bulkAll=event.target.closest('[data-bulk-select-all]');
  if(bulkAll){
    const resource=bulkAll.dataset.bulkSelectAll;
    byId('content').querySelectorAll(`[data-bulk-select="${resource}"]`).forEach(box=>{box.checked=bulkAll.checked;const key=`${resource}:${box.value}`;box.checked?bulkSelection.add(key):bulkSelection.delete(key);});
    if(resource==='orders')endOrderMatchingSelection();
    syncBulkSelectionUi(resource);return;
  }
  const bulk=event.target.closest('[data-bulk-select]');
  if(bulk){const key=`${bulk.dataset.bulkSelect}:${bulk.value}`;bulk.checked?bulkSelection.add(key):bulkSelection.delete(key);if(bulk.dataset.bulkSelect==='orders')endOrderMatchingSelection();syncBulkSelectionUi(bulk.dataset.bulkSelect);}
});

function status(message) { byId('app-status').textContent = message || ''; }
const DEFAULT_VARIANT_SIZE='One Size';
const DEFAULT_VARIANT_COLOUR='Default';
const STORE_CATEGORIES=["Clothing & Fashion","Footwear","Accessories","Beauty & Personal Care","Electronics","Gifts","Groceries","Home & Living","Health & Pharmacy","Health & Nutrition","Baby Care","Pet Supplies","Mobile Accessories","Automotive Accessories","Toys & Games","Stationery & Books","Sports & Fitness","Hardware & Tools","General Store"];
const PRODUCT_OPTION_MODE_VALUES=new Set(['single','size','colour','both']);
function defaultProductOptionMode(category){return ['Clothing & Fashion','Footwear'].includes(category)?'both':'single';}
function inferProductOptionMode(item){
  const explicit=String(item?.attributes?.optionMode||''); if(PRODUCT_OPTION_MODE_VALUES.has(explicit))return explicit;
  const variants=Array.isArray(item?.variants)?item.variants:[];
  const sizes=new Set(variants.map(row=>String(row.size||'').trim()).filter(Boolean));
  const colours=new Set(variants.map(row=>String(row.colourName||item?.colourName||'').trim()).filter(Boolean));
  const meaningfulSize=Array.from(sizes).some(value=>value!==DEFAULT_VARIANT_SIZE);
  const meaningfulColour=Array.from(colours).some(value=>value!==DEFAULT_VARIANT_COLOUR&&value!=='Multi');
  if(meaningfulSize&&meaningfulColour)return 'both'; if(meaningfulSize)return 'size'; if(meaningfulColour)return 'colour'; return 'single';
}
function productOptionModeLabel(mode){return ({single:'Single stock (no size/colour)',size:'Size / volume only',colour:'Colour / shade only',both:'Colour + size'})[mode]||mode;}
function newColourCard(source={}) {
  const key=typeof crypto?.randomUUID==='function'?crypto.randomUUID():`colour-${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return {cardKey:key,colourName:source.colourName||'',colourHex:source.colourHex||'',imageUrls:Array.isArray(source.imageUrls)?source.imageUrls.filter(value=>typeof value==='string'):[],pendingFiles:[],httpsDraft:'',sizes:Array.isArray(source.sizes)&&source.sizes.length?source.sizes.map(size=>({id:typeof size.id==='string'?size.id:undefined,size:size.size||'',inventory:Number.isInteger(size.inventory)?size.inventory:0})):[{size:'',inventory:0}]};
}
function filePreview(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onerror=()=>reject(new Error('The selected image could not be read.'));reader.onload=()=>resolve(String(reader.result||''));reader.readAsDataURL(file);});}
async function queueColourFiles(colour,files){
  const selected=Array.from(files||[]); if(!selected.length)return;
  if(colour.imageUrls.length+colour.pendingFiles.length+selected.length>8)throw new Error('Each colour can have at most 8 images.');
  for(const file of selected){validateAdminImageFile(file);colour.pendingFiles.push({file,preview:await filePreview(file)});}
}
async function uploadColourVariantImages(colours){
  for(const colour of colours){const httpsUrls=String(colour.httpsDraft||'').split(/\r?\n/).map(value=>value.trim()).filter(Boolean);const count=colour.imageUrls.length+httpsUrls.length+colour.pendingFiles.length;if(count<1||count>8)throw new Error('Each colour needs between 1 and 8 images.');}
  const total=colours.reduce((sum,colour)=>sum+colour.pendingFiles.length,0); let offset=0;
  const result=[];
  for(const colour of colours){const files=colour.pendingFiles.map(entry=>entry.file);const uploaded=files.length?await uploadAdminProductImages(files,offset,total):[];offset+=files.length;const httpsUrls=String(colour.httpsDraft||'').split(/\r?\n/).map(value=>value.trim()).filter(Boolean);result.push({colourName:colour.colourName,colourHex:colour.colourHex||undefined,imageUrls:[...colour.imageUrls,...httpsUrls,...uploaded],sizes:colour.sizes.map(size=>({...size,inventory:Number(size.inventory)}))});}
  return result;
}
function formDialog(title, fields, submitLabel='Continue') {
  return new Promise(resolve => {
    const dialog=byId('admin-dialog');
    const form=byId('admin-dialog-form');
    const fieldsRoot=byId('admin-dialog-fields');
    byId('admin-dialog-title').textContent=title;
    byId('admin-dialog-submit').textContent=submitLabel;
    byId('admin-dialog-error').textContent='';
    fieldsRoot.replaceChildren();
    let colourVariantsGetter=null;
    const controlsByName=new Map();
    for(const field of fields){
      if(field.type==='note'){
        const note=document.createElement('div');note.className='dialog-note';
        for(const line of field.lines){const text=document.createElement('p');text.textContent=line;note.appendChild(text);}
        fieldsRoot.appendChild(note);continue;
      }
      if(field.type==='colourVariants'){
        const section=document.createElement('section');section.className='variant-editor';
        const heading=document.createElement('h3');heading.textContent=field.label;section.appendChild(heading);
        const hint=document.createElement('p');hint.className='muted';section.appendChild(hint);
        const cards=document.createElement('div');cards.className='variant-cards';section.appendChild(cards);
        const addColour=document.createElement('button');addColour.type='button';addColour.className='secondary';addColour.textContent='+ Add another colour / shade';section.appendChild(addColour);
        const modeControl=controlsByName.get('optionMode');
        const currentMode=()=>PRODUCT_OPTION_MODE_VALUES.has(modeControl?.value)?modeControl.value:'both';
        const colours=Array.isArray(field.value)&&field.value.length?field.value.map(newColourCard):[newColourCard()];
        const makeInput=(text,value,type='text')=>{const label=document.createElement('label');label.textContent=text;const control=document.createElement(type==='textarea'?'textarea':'input');control.value=value??'';if(type!=='textarea')control.type=type;label.appendChild(control);return [label,control];};
        const tile=(source,labelText,onRemove,isLocal=true)=>{const node=document.createElement('div');node.className='image-tile';if(isLocal){const image=document.createElement('img');image.src=source;image.alt=labelText;image.loading='lazy';node.appendChild(image);}else{const text=document.createElement('span');text.textContent=labelText;text.title=source;node.appendChild(text);}const remove=document.createElement('button');remove.type='button';remove.className='danger';remove.textContent='Remove';remove.onclick=onRemove;node.appendChild(remove);return node;};
        const render=()=>{
          const mode=currentMode(),usesColour=mode==='colour'||mode==='both',usesSize=mode==='size'||mode==='both';
          hint.textContent=mode==='single'?'Add product images and one stock quantity. Size and colour are not required.':mode==='size'?'Add sizes or volumes (for example 50 ml / 100 ml) with stock. Colour is not required.':mode==='colour'?'Add colours or shades with stock. Size is not required.':'Each colour has its own images, sizes and stock. Local files upload only when you save.';
          addColour.hidden=!usesColour; cards.replaceChildren();
          const visibleColours=usesColour?colours:colours.slice(0,1);
          visibleColours.forEach((colour,index)=>{
          if(!colour.sizes.length)colour.sizes.push({size:'',inventory:0});
          const card=document.createElement('article');card.className='variant-card';card.dataset.cardKey=colour.cardKey;const title=document.createElement('h4');title.textContent=usesColour?`Colour / shade ${index+1}`:'Product images & stock';card.appendChild(title);
          if(usesColour){const grid=document.createElement('div');grid.className='dialog-fields';const [nameLabel,name]=makeInput('Colour / shade name',colour.colourName);const [hexLabel,hex]=makeInput('Colour hex (optional)',colour.colourHex);name.oninput=()=>colour.colourName=name.value;hex.oninput=()=>colour.colourHex=hex.value;grid.append(nameLabel,hexLabel);card.appendChild(grid);}
          const sizesTitle=document.createElement('strong');sizesTitle.textContent=usesSize?'Sizes / volumes & stock':'Stock';card.appendChild(sizesTitle);const sizes=document.createElement('div');sizes.className='variant-sizes';
          const visibleSizes=usesSize?colour.sizes:colour.sizes.slice(0,1);
          visibleSizes.forEach((size,sizeIndex)=>{const row=document.createElement('div');row.className='variant-size-row';const [stockLabel,stockInput]=makeInput('Stock',String(size.inventory),'number');stockInput.min='0';stockInput.step='1';stockInput.oninput=()=>size.inventory=Number(stockInput.value);if(usesSize){const [sizeLabel,sizeInput]=makeInput(mode==='size'?'Size / volume':'Size',size.size);sizeInput.oninput=()=>size.size=sizeInput.value;row.append(sizeLabel,stockLabel);}else row.append(stockLabel);if(usesSize&&colour.sizes.length>1){const remove=document.createElement('button');remove.type='button';remove.className='danger';remove.textContent='Remove size';remove.onclick=()=>{colour.sizes.splice(sizeIndex,1);render();};row.appendChild(remove);}sizes.appendChild(row);});card.appendChild(sizes);
          if(usesSize){const addSize=document.createElement('button');addSize.type='button';addSize.className='secondary';addSize.textContent='+ Add size / volume';addSize.onclick=()=>{colour.sizes.push({size:'',inventory:0});render();};card.appendChild(addSize);}
          const images=document.createElement('div');images.className='image-tiles';colour.imageUrls.forEach((url,imageIndex)=>images.appendChild(tile(url,`Existing image ${imageIndex+1}`,()=>{colour.imageUrls.splice(imageIndex,1);render();},url.startsWith('/media/product-images/'))));colour.pendingFiles.forEach((entry,imageIndex)=>images.appendChild(tile(entry.preview,`Pending image ${imageIndex+1}`,()=>{colour.pendingFiles.splice(imageIndex,1);render();},true)));card.appendChild(images);
          const uploadLabel=document.createElement('label');uploadLabel.textContent='Choose product images from this PC';const upload=document.createElement('input');upload.type='file';upload.accept=ADMIN_IMAGE_ACCEPT;upload.multiple=true;upload.onchange=async()=>{try{await queueColourFiles(colour,upload.files);render();}catch(cause){byId('admin-dialog-error').textContent=cause.message;}finally{upload.value='';}};uploadLabel.appendChild(upload);card.appendChild(uploadLabel);
          const [urlsLabel,urls]=makeInput('HTTPS image URLs (optional fallback)',colour.httpsDraft,'textarea');urls.oninput=()=>colour.httpsDraft=urls.value;card.appendChild(urlsLabel);
          if(usesColour&&colours.length>1){const removeColour=document.createElement('button');removeColour.type='button';removeColour.className='danger';removeColour.textContent='Remove colour / shade';removeColour.onclick=()=>{colours.splice(index,1);render();};card.appendChild(removeColour);}cards.appendChild(card);
        });};
        addColour.onclick=()=>{colours.push(newColourCard());render();};
        if(modeControl){modeControl.addEventListener('change',render);modeControl.addEventListener('option-mode-sync',render);}
        colourVariantsGetter=()=>{const mode=currentMode(),usesColour=mode==='colour'||mode==='both',usesSize=mode==='size'||mode==='both';const source=usesColour?colours:colours.slice(0,1);const normalized=source.map(colour=>({cardKey:colour.cardKey,colourName:usesColour?String(colour.colourName||'').trim():DEFAULT_VARIANT_COLOUR,colourHex:usesColour?(String(colour.colourHex||'').trim()||undefined):undefined,imageUrls:colour.imageUrls.map(value=>String(value).trim()).filter(Boolean),httpsDraft:colour.httpsDraft,pendingFiles:[...colour.pendingFiles],sizes:(usesSize?colour.sizes:colour.sizes.slice(0,1)).map(size=>({...(size.id?{id:size.id}:{}),size:usesSize?String(size.size||'').trim():DEFAULT_VARIANT_SIZE,inventory:Number(size.inventory)}))}));if(!normalized.length||normalized.some(colour=>!colour.colourName||!colour.sizes.length||colour.sizes.some(size=>!size.size||!Number.isInteger(size.inventory)||size.inventory<0)))throw new Error(usesColour||usesSize?'Complete the selected product options and enter valid stock.':'Enter a valid stock quantity.');return normalized;};
        render();fieldsRoot.appendChild(section);continue;
      }
      if(field.type==='photoLabels'){
        const section=document.createElement('section');section.className='photo-label-editor';
        const heading=document.createElement('h3');heading.textContent=field.label;section.appendChild(heading);
        const hint=document.createElement('p');hint.className='muted';hint.textContent=field.help||'';section.appendChild(hint);
        const grid=document.createElement('div');grid.className='image-tiles';
        (field.images||[]).forEach((url,index)=>{
          const tile=document.createElement('label');tile.className='image-tile';
          const image=document.createElement('img');image.src=url;image.alt='Photo '+(index+1);image.loading='lazy';
          const select=document.createElement('select');select.name='photoLabel'+index;
          for(const option of ['',...(field.labels||[])]){const node=document.createElement('option');node.value=option;node.textContent=option||'No label';select.appendChild(node);}
          select.value=(field.value||{})[url]||'';
          tile.append(image,select);grid.appendChild(tile);
        });
        section.appendChild(grid);fieldsRoot.appendChild(section);continue;
      }
      const label=document.createElement('label'); label.className='dialog-field'; label.textContent=field.label;
      if(field.required===true){const required=document.createElement('span');required.className='field-required';required.textContent='Required';label.appendChild(required);}
      if(field.type==='textarea'||field.type==='file'||field.fullWidth===true)label.classList.add('dialog-field-wide');
      const control=field.type==='textarea'?document.createElement('textarea'):field.type==='select'?document.createElement('select'):document.createElement('input');
      control.name=field.name; control.required=field.required===true; controlsByName.set(field.name,control);
      if(field.type==='select'){for(const option of field.options||[]){const node=document.createElement('option');node.value=option.value;node.textContent=option.label;control.appendChild(node);}}
      else if(field.type&&field.type!=='textarea')control.type=field.type;
      if(field.accept)control.accept=field.accept; if(field.multiple)control.multiple=true;
      control.value=field.value??'';
      if(field.placeholder)control.placeholder=field.placeholder;
      if(field.minLength)control.minLength=field.minLength;
      if(field.maxLength)control.maxLength=field.maxLength;
      if(field.min!==undefined)control.min=String(field.min);
      if(field.max!==undefined)control.max=String(field.max);
      if(field.step!==undefined)control.step=String(field.step);
      label.appendChild(control);
      if(field.help){const help=document.createElement('small');help.className='field-help';help.textContent=field.help;label.appendChild(help);}
      if(field.type==='file'&&field.previewImages){const preview=document.createElement('div');preview.className='image-preview-grid';label.appendChild(preview);attachImagePreview(control,preview);}
      fieldsRoot.appendChild(label);
    }
    const categoryControl=controlsByName.get('category'),optionModeControl=controlsByName.get('optionMode');
    const v4ySubcategory=controlsByName.get('subcategory');
    if(categoryControl&&v4ySubcategory&&v4ySubcategory.tagName==='INPUT'){
      const suggestions=document.createElement('datalist');
      suggestions.id='v4y-catalog-subcats-20261020';
      v4ySubcategory.setAttribute('list',suggestions.id);
      v4ySubcategory.parentElement.appendChild(suggestions);
      const update=()=>{
        suggestions.replaceChildren();
        for(const label of (V4Y_PRODUCT_SUBCATS_20261020[categoryControl.value]||[])){
          const option=document.createElement('option');option.value=label;suggestions.appendChild(option);
        }
      };
      categoryControl.addEventListener('change',()=>{v4ySubcategory.value='';update();});
      update();
    }

    const optionModeField=fields.find(field=>field.name==='optionMode');
    if(categoryControl&&optionModeControl&&optionModeField?.autoCategoryDefault){let touched=false;optionModeControl.addEventListener('change',event=>{if(event.isTrusted)touched=true;});categoryControl.addEventListener('change',()=>{if(touched)return;optionModeControl.value=defaultProductOptionMode(categoryControl.value);optionModeControl.dispatchEvent(new Event('option-mode-sync'));});}
    let settled=false;
    const finish=value=>{if(settled)return;settled=true;form.onsubmit=null;byId('admin-dialog-cancel').onclick=null;dialog.oncancel=null;if(dialog.open)dialog.close();resolve(value);};
    form.onsubmit=event=>{event.preventDefault();if(!form.reportValidity())return;try{const values=Object.fromEntries(new FormData(form).entries());for(const field of fields){if(field.type==='file'&&field.multiple)values[field.name]=Array.from(form.elements[field.name]?.files||[]);}if(colourVariantsGetter)values.colourVariants=colourVariantsGetter();finish(values);}catch(cause){byId('admin-dialog-error').textContent=cause.message;}};
    byId('admin-dialog-cancel').onclick=()=>finish(null);
    dialog.oncancel=event=>{event.preventDefault();finish(null);};
    dialog.showModal();
    fieldsRoot.querySelector('input,textarea,select')?.focus();
  });
}

const ADMIN_IMAGE_TYPES=new Set(['image/jpeg','image/png','image/webp','image/heic','image/heif']);
const ADMIN_IMAGE_ACCEPT='image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif';
const ADMIN_IMAGE_TARGET_BYTES=450*1024;
const ADMIN_IMAGE_MAX_BYTES=500*1024;
function adminImageType(file){
  const direct=String(file?.type||'').trim().toLowerCase();
  if(direct)return direct;
  const extension=String(file?.name||'').split('.').pop()?.toLowerCase()||'';
  return ({jpg:'image/jpeg',jpeg:'image/jpeg',png:'image/png',webp:'image/webp',heic:'image/heic',heif:'image/heif'})[extension]||'';
}
function validateAdminImageFile(file,prefix=''){
  if(!(file instanceof File)||file.size<=0)throw new Error(`${prefix}Invalid image file.`);
  if(!ADMIN_IMAGE_TYPES.has(adminImageType(file)))throw new Error(`${prefix}Unsupported image type. Choose JPG, PNG, WebP, HEIC or HEIF.`);
  if(file.size>12*1024*1024)throw new Error(`${prefix}Image exceeds maximum allowed size of 12 MB before optimization.`);
}
function attachImagePreview(control,root){
  const render=()=>{root.replaceChildren();for(const [index,file] of Array.from(control.files||[]).entries()){
    const card=document.createElement('div');card.className='image-preview-card';const image=document.createElement('img');image.alt=`Preview ${file.name}`;const reader=new FileReader();reader.onload=()=>{if(typeof reader.result==='string')image.src=reader.result;};reader.readAsDataURL(file);
    const meta=document.createElement('span');meta.className='image-preview-meta';meta.textContent=`${file.name} - ${Math.max(1,Math.round(file.size/1024))} KB`;const remove=document.createElement('button');remove.type='button';remove.className='image-preview-remove';remove.textContent='Remove';remove.onclick=event=>{event.preventDefault();event.stopPropagation();const transfer=new DataTransfer();Array.from(control.files||[]).forEach((candidate,candidateIndex)=>{if(candidateIndex!==index)transfer.items.add(candidate);});control.files=transfer.files;render();};card.append(image,meta,remove);root.appendChild(card);
  }};control.addEventListener('change',render);render();
}
async function decodeAdminImage(file){
  if(typeof createImageBitmap==='function'){
    try{
      const bitmap=await createImageBitmap(file,{imageOrientation:'from-image'});
      return {source:bitmap,width:bitmap.width,height:bitmap.height,close:()=>bitmap.close?.()};
    }catch{}
  }
  const dataUrl=await new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>typeof reader.result==='string'?resolve(reader.result):reject(new Error('Image decode failed.'));
    reader.onerror=()=>reject(new Error('Image decode failed.'));
    reader.readAsDataURL(file);
  });
  const image=await new Promise((resolve,reject)=>{
    const candidate=new Image();
    candidate.onload=()=>resolve(candidate);
    candidate.onerror=()=>reject(new Error('Image decode failed.'));
    candidate.src=dataUrl;
  });
  const width=image.naturalWidth||image.width;
  const height=image.naturalHeight||image.height;
  if(!width||!height)throw new Error('Image decode failed.');
  return {source:image,width,height,close:()=>{}};
}
async function prepareAdminProductImage(file){
  validateAdminImageFile(file);
  let decoded;
  try{decoded=await decodeAdminImage(file);}catch{throw new Error(`Image ${file.name} could not be decoded. On iPhone, choose it from Photos or export it as JPEG.`);}
  try{
    const fit=max=>{const scale=Math.min(1,max/Math.max(decoded.width,decoded.height));return {width:Math.max(1,Math.round(decoded.width*scale)),height:Math.max(1,Math.round(decoded.height*scale))};};
    const render=max=>{const size=fit(max);const canvas=document.createElement('canvas');canvas.width=size.width;canvas.height=size.height;const context=canvas.getContext('2d');if(!context)throw new Error('Image compression failed.');context.drawImage(decoded.source,0,0,size.width,size.height);return canvas;};
    const make=(canvas,quality)=>new Promise((resolve,reject)=>canvas.toBlob(blob=>blob?resolve(blob):reject(new Error('Image compression failed.')),'image/webp',quality));
    const profiles=[
      [1600,[.82,.72,.62,.52]],
      [1400,[.62,.52,.44]],
      [1200,[.56,.48,.40]],
      [1000,[.50,.42,.34]],
      [800,[.46,.38,.30]],
      [640,[.42,.34,.28]],
    ];
    let smallest=null;
    for(const [max,qualities] of profiles){
      const canvas=render(max);
      for(const quality of qualities){
        const blob=await make(canvas,quality);
        if(!smallest||blob.size<smallest.size)smallest=blob;
        if(blob.size<=ADMIN_IMAGE_TARGET_BYTES)return blob;
      }
    }
    if(smallest&&smallest.size<=ADMIN_IMAGE_MAX_BYTES)return smallest;
    throw new Error('Image is still too large after compression.');
  }finally{decoded?.close?.();}
}
async function adminEncodedImageType(blob){
  const bytes=new Uint8Array(await blob.slice(0,16).arrayBuffer());
  if(bytes.length>=12&&bytes[0]===0x52&&bytes[1]===0x49&&bytes[2]===0x46&&bytes[3]===0x46&&bytes[8]===0x57&&bytes[9]===0x45&&bytes[10]===0x42&&bytes[11]===0x50)return {contentType:'image/webp',extension:'webp'};
  if(bytes.length>=3&&bytes[0]===0xff&&bytes[1]===0xd8&&bytes[2]===0xff)return {contentType:'image/jpeg',extension:'jpg'};
  if(bytes.length>=8&&bytes[0]===0x89&&bytes[1]===0x50&&bytes[2]===0x4e&&bytes[3]===0x47&&bytes[4]===0x0d&&bytes[5]===0x0a&&bytes[6]===0x1a&&bytes[7]===0x0a)return {contentType:'image/png',extension:'png'};
  throw new Error('Optimized image format could not be verified.');
}
async function blobBase64(blob){const bytes=new Uint8Array(await blob.arrayBuffer());let binary='';for(let i=0;i<bytes.length;i+=0x8000)binary+=String.fromCharCode(...bytes.subarray(i,i+0x8000));return btoa(binary);}
async function adminImageUploadPayload(file,blob){
  const encoded=await adminEncodedImageType(blob);
  return {fileName:`${file.name.replace(/\.[^.]+$/,'').slice(0,80)||'product'}.${encoded.extension}`,contentType:encoded.contentType,dataBase64:await blobBase64(blob)};
}
async function uploadAdminProductImages(files,progressOffset=0,progressTotal=null){const urls=[];const total=progressTotal??files.length;for(const [index,file] of (files||[]).entries()){validateAdminImageFile(file);status(`Uploading ${file.name} (${progressOffset+index+1} of ${total})...`);const blob=await prepareAdminProductImage(file);const result=await api('/api/admin/product-images',{method:'POST',body:JSON.stringify(await adminImageUploadPayload(file,blob))});urls.push(result.image.url);}return urls;}

function parseVariants(raw) {
  const rows=String(raw||'').split(',').map(value=>value.trim()).filter(Boolean).map(value=>{
    const split=value.lastIndexOf(':');
    if(split<=0)throw new Error('Use size:stock format, for example S:5, M:8, L:2.');
    const size=value.slice(0,split).trim(); const inventory=Number(value.slice(split+1).trim());
    if(!size||!Number.isInteger(inventory)||inventory<0||inventory>100000)throw new Error('Each size needs a valid whole-number stock.');
    return {size,inventory};
  });
  if(!rows.length)throw new Error('Add at least one size and stock row.');
  return rows;
}
async function createOwnerAccount(){
  const values=await formDialog('Create store owner account',[
    {name:'name',label:'Store owner full name',required:true,maxLength:80},
    {name:'phone',label:'Mobile number (required; used for OTP login)',required:true,maxLength:20},
    {name:'email',label:'Store owner email (optional)',type:'email',maxLength:254},
    {name:'password',label:'Temporary password (8+ characters; email login if provided)',type:'password',required:true,minLength:8,maxLength:256},
  ],'Create owner account'); if(!values)return;
  await api('/api/admin/customers',{method:'POST',body:JSON.stringify({name:values.name,email:values.email||undefined,phone:values.phone,password:values.password})});
  status(`Owner account created for ${values.phone}. Mobile OTP login is ready${values.email?'; email/password login is also available.':'.'}`);
}
async function resetCustomerPassword(userId){
  const values=await formDialog('Reset customer password',[{name:'password',label:'New temporary password (8+ characters)',type:'password',required:true,minLength:8,maxLength:256}],'Reset password'); if(!values)return;
  await api(`/api/admin/customers/${encodeURIComponent(userId)}/password`,{method:'PATCH',body:JSON.stringify({password:values.password})});
  status('Temporary password updated. Existing sessions were signed out.');
}
async function createLocalStore(){
  const values=await formDialog('Create local store',[
    {name:'ownerUserId',label:'Owner customer ID',required:true,maxLength:128},
    {name:'shopName',label:'Store name',required:true,maxLength:100},
    {name:'ownerName',label:'Owner name',required:true,maxLength:80},
    {name:'category',label:'Category',type:'select',required:true,value:STORE_CATEGORIES[0],options:STORE_CATEGORIES.map(value=>({value,label:value}))},
    {name:'description',label:'Store description',type:'textarea',required:true,maxLength:1000},
    {name:'address',label:'Store address',type:'textarea',required:true,maxLength:250},
    {name:'city',label:'City',required:true,value:'Neemuch',maxLength:80},
    {name:'state',label:'State',required:true,value:'Madhya Pradesh',maxLength:80},
    {name:'pincode',label:'Pincode',required:true,value:'458441',maxLength:6},
    {name:'businessInformation',label:'Business information (optional)',type:'textarea',maxLength:1000},
    {name:'bannerUpload',label:'Store cover image (optional)',type:'file',accept:ADMIN_IMAGE_ACCEPT},
    {name:'logoUpload',label:'Store logo (optional)',type:'file',accept:ADMIN_IMAGE_ACCEPT},
  ],'Create and activate store'); if(!values)return;
  const payload={ownerUserId:values.ownerUserId,shopName:values.shopName,ownerName:values.ownerName,category:values.category,description:values.description,address:values.address,city:values.city,state:values.state,pincode:values.pincode,businessInformation:values.businessInformation||undefined};
  if(values.bannerUpload instanceof File&&values.bannerUpload.size){payload.bannerImage=(await uploadAdminProductImages([values.bannerUpload]))[0];}
  if(values.logoUpload instanceof File&&values.logoUpload.size){payload.logoImage=(await uploadAdminProductImages([values.logoUpload]))[0];}
  const result=await api('/api/admin/vendors',{method:'POST',body:JSON.stringify(payload)});
  const created=result?.application;
  if(!created?.id||created.status!=='ACTIVE'||created.submittedByUserId!==values.ownerUserId){
    throw new Error('The store response could not be verified. Refresh Shop Applications before trying again.');
  }
  const persisted=(await api('/api/admin/vendors')).applications.find(item=>item.id===created.id&&item.submittedByUserId===values.ownerUserId&&item.status==='ACTIVE');
  if(!persisted){
    throw new Error(`Store ${created.id} was created but could not be verified in Shop Applications. Refresh before retrying.`);
  }
  status(`${persisted.shopName} created and verified ACTIVE ? ${persisted.id}`);
}
async function editStore(button){
  const item=currentVendors.find(store=>store.id===button.dataset.id); if(!item)throw new Error('Store details are no longer available. Refresh and try again.');
  const values=await formDialog(`Edit ${item.shopName}`,[
    {name:'shopName',label:'Store name',required:true,value:item.shopName||'',maxLength:100},
    {name:'ownerName',label:'Owner / contact name',required:true,value:item.ownerName||'',maxLength:80},
    {name:'category',label:'Category',type:'select',required:true,value:STORE_CATEGORIES.includes(item.category)?item.category:'',options:[{value:'',label:'Choose a current category'},...STORE_CATEGORIES.map(value=>({value,label:value}))]},
    {name:'description',label:'Store description',type:'textarea',required:true,value:item.description||'',maxLength:1000},
    {name:'address',label:'Store address',type:'textarea',required:true,value:item.address||'',maxLength:250},
    {name:'city',label:'City',required:true,value:item.city||'Neemuch',maxLength:80},
    {name:'state',label:'State',required:true,value:item.state||'Madhya Pradesh',maxLength:80},
    {name:'pincode',label:'Pincode',required:true,value:item.pincode||'458441',maxLength:6},
    {name:'businessInformation',label:'Business information (optional)',type:'textarea',value:item.businessInformation||'',maxLength:1000},
    {name:'bannerUpload',label:'Replace store cover (optional)',type:'file',accept:ADMIN_IMAGE_ACCEPT},
    {name:'logoUpload',label:'Replace store logo (optional)',type:'file',accept:ADMIN_IMAGE_ACCEPT},
  ],'Save Store Changes'); if(!values)return;
  const payload={shopName:values.shopName,ownerName:values.ownerName,category:values.category,description:values.description,address:values.address,city:values.city,state:values.state,pincode:values.pincode,businessInformation:values.businessInformation||undefined};
  if(values.bannerUpload instanceof File&&values.bannerUpload.size){payload.bannerImage=(await uploadAdminProductImages([values.bannerUpload]))[0];}
  if(values.logoUpload instanceof File&&values.logoUpload.size){payload.logoImage=(await uploadAdminProductImages([values.logoUpload]))[0];}
  await api(`/api/admin/vendors/${encodeURIComponent(item.id)}/details`,{method:'PATCH',body:JSON.stringify(payload)});
  status(`${values.shopName} store details updated.`);
}

const PRODUCT_DEPARTMENTS=['men','women','kids','unisex'];
const PRODUCT_CATEGORIES=STORE_CATEGORIES;
const V4Y_PRODUCT_SUBCATS_20261020={"Clothing & Fashion":["T-Shirts","Shirts","Jeans","Trousers","Kurta Sets","Anarkali Sets","Sports Bra","Kids Nightwear & Co-ord Sets","Kurtas & Kurtis","Sarees","Blouses","Petticoats","Dresses","Tops","Co-ord Sets","Innerwear","Activewear","Kids Clothing"],"Footwear":["Sports Shoes","Running Shoes","Sneakers","Women's Footwear","Flats","Loafers","Walkers","Casual Shoes","Formal Shoes","Sandals","Slippers & Flip-Flops","Sliders","Clogs & Crocs","Heels","School Shoes"],"Accessories":["Watches","Analog Watches","Digital Watches","Handkerchiefs","Bracelets","Clutch Bags","Decorative Lace","Smart Watches","Fashion Jewellery","Earrings","Necklaces","Bangles","Rings","Handbags","Tote Bags","Backpacks","Wallets","Belts","Hair Accessories","Sunglasses"],"Beauty & Personal Care":["Skin Care","Face Wash","Face Cream","Hair Shampoos","Hair Conditioner","Soaps & Body washes","Creams & Moisturizers","Body Lotion","Body Spray","Body Wash","Hair Oil","Hair Care","Shampoo","Conditioner","Perfume","Deodorant","Makeup","Feminine Care","Oral Care","Bath & Body","Grooming"],"Electronics":["Mobile Phones","Mobile Accessories","Power Tools & Accessories","Personal Care Appliances","Chargers","Power Banks","Audio Accessories","Smart Devices","Electrical Accessories","Home Electronics"],"Gifts":["Gift Hampers","Gift Sets","Gift Box","Decorative Roses","Greeting Cards","Personalised Gifts","Decorative Gifts","Soft Toys"],"Groceries":["Rice & Grains","Flour & Atta","Pulses & Dals","Oil & Ghee","Sugar & Salt","Spices","Tea & Coffee","Breakfast Cereals","Jams & Honey","Snacks","Beverages","Detergents & Cleaning"],"Home & Living":["Bedsheets & Covers","Bath Linens","Bathroom Fittings","Electrical Lighting","Plumbing Supplies","Towels","Kitchenware","Cookware","Home Appliances","Juicers & Mixers","Home Decor","Storage & Organisers","Household Essentials"],"Health & Pharmacy":["Health & Personal Care","First Aid","OTC Medicines","Medical Devices","Wellness Essentials","Hygiene","Pharmacy Products"],"Health & Nutrition":["Protein Powder","Whey Protein","Plant Protein","Creatine","Pre-Workout","Mass Gainers","Amino Acids & BCAA","Vitamins & Minerals","Health Supplements","Sports Nutrition","Protein Bars","Healthy Snacks","Electrolytes & Hydration"],"Baby Care":["Baby Food","Infant Formula","Baby Skin Care","Diapers & Wipes","Feeding Accessories","Baby Clothing","Baby Bath"],"Pet Supplies":["Dog Food","Cat Food","Pet Treats","Pet Grooming","Pet Accessories","Pet Toys","Pet Health"],"Mobile Accessories":["Phone Back Covers","Transparent Back Covers","Tempered Glass","Camera Lens Protectors","Phone Chargers","Wireless Chargers","Cables","Phone Stands","Earphones"],"Automotive Accessories":["Car Dashboard Accessories","Car Chargers","Car Phone Holders","Car Cleaning","Car Fragrances","Two-Wheeler Accessories"],"Toys & Games":["Remote Control Toys","Board Games","Outdoor Toys","Educational Toys","Soft Toys","Action Figures"],"Stationery & Books":["Notebooks","Pens & Pencils","Office Supplies","School Supplies","Books","Art & Craft"],"Sports & Fitness":["Fitness Accessories","Massage & Recovery","Sports Equipment","Yoga Accessories","Gym Accessories","Outdoor Gear"],"Hardware & Tools":["Plumbing & Fittings","Bathroom Fittings","Electrical Supplies","Hand Tools","Power Tools","Fasteners & Adhesives","Tapes & Sealants","Utility Hardware"],"General Store":["Daily Essentials","Household Supplies","Assorted Products","Utility Items"]};
const PRODUCT_OPTION_MODES=[
  {value:'single',label:'Single stock - no size or colour'},
  {value:'size',label:'Size / volume only'},
  {value:'colour',label:'Colour / shade only'},
  {value:'both',label:'Colour + size'},
];
const DELIVERY_OPTIONS=[{value:'normal',label:'Site-wide: Normal Mon-Fri; Normal + Express Sat-Sun'}];

function downloadProductCsvTemplate(){
  const header=['name','description','brand','department','category','subcategory','deliveryType','price','originalPrice','variants','colourName','colourHex','commissionPercent','imageFile','imageUrls'];
  const sample=['Campus Sports Shoes','Sports shoes','Campus','unisex','Footwear','','normal','1720','1720','6:5, 7:5, 8:5, 9:5, 10:5','Multi Color (White/Blue/Green)','','','product1_main.jpg|product1_side.jpg|product1_back.jpg',''];
  const quote=value=>`"${String(value).replaceAll('"','""')}"`;const blob=new Blob([[header,sample].map(row=>row.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='vibe4you-product-import-template.csv';link.click();URL.revokeObjectURL(link.href);
}
function downloadColourProductCsvTemplate(){
  const header=['name','description','brand','department','category','subcategory','deliveryType','price','originalPrice','variants','colourName','colourHex','commissionPercent','imageFile','imageUrls','productGroup'];
  const common=['Laive Everyday Handbag','Stylish everyday handbag for women','Laive','women','Accessories','Handbags','normal','950','1299'];
  const black=[...common,'One Size:2','Black','#000000','','black-front.jpg|black-side.jpg','','LAIVE-BAG-001'];
  const brown=[...common,'One Size:3','Brown','#8B4513','','brown-front.jpg|brown-side.jpg','','LAIVE-BAG-001'];
  const quote=value=>String.fromCharCode(34)+String(value).replaceAll(String.fromCharCode(34),'""')+String.fromCharCode(34);
  const blob=new Blob([[header,black,brown].map(row=>row.map(quote).join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'});
  const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='vibe4you-multicolour-product-import-template.csv';link.click();URL.revokeObjectURL(link.href);
}
function parseCsv(text){
  const rows=[];let row=[];let field='';let quoted=false;for(let i=0;i<text.length;i++){const ch=text[i];if(quoted){if(ch==='"'&&text[i+1]==='"'){field+='"';i++;}else if(ch==='"')quoted=false;else field+=ch;continue;}if(ch==='"'){quoted=true;continue;}if(ch===','){row.push(field);field='';continue;}if(ch==='\n'){row.push(field.replace(/\r$/,''));rows.push(row);row=[];field='';continue;}field+=ch;}if(quoted)throw new Error('CSV has an unterminated quoted field.');if(field||row.length){row.push(field.replace(/\r$/,''));rows.push(row);}return rows.filter(candidate=>candidate.some(value=>value.trim()));
}
function csvImageRequirements(text){
  const rows=parseCsv(text);if(rows.length<2)throw new Error('CSV needs a header row and at least one product.');const headers=rows[0].map((value,index)=>(index===0?value.replace(/^\uFEFF/,''):value).trim());if(new Set(headers).size!==headers.length)throw new Error('CSV headers must be unique.');
  const required=['name','description','department','category','price','variants','colourName'];for(const key of required)if(!headers.includes(key))throw new Error(`CSV is missing required column: ${key}`);if(!headers.includes('imageFile')&&!headers.includes('imageUrls'))throw new Error('CSV requires imageFile or imageUrls.');const requirements=[],groups=new Map();let productRows=0,ungrouped=0;
  for(const row of rows.slice(1)){
    if(!row.some(value=>value.trim()))continue;
    productRows+=1;
    const values=Object.fromEntries(headers.map((key,index)=>[key,(row[index]??'').trim()]));
    const commission=(values.commissionPercent||'').trim();
    if(commission&&!/^(?:100(?:\.0{1,2})?|\d{1,2}(?:\.\d{1,2})?)$/.test(commission))
      throw new Error('Row '+productRows+': Commission must be a percentage between 0 and 100, with up to two decimals.');
    const local=values.imageFile?values.imageFile.split('|').map(value=>value.trim()):[];
    const direct=(values.imageUrls||'').split('|').map(value=>value.trim()).filter(Boolean);
    if(local.some(fileName=>!fileName))throw new Error('Row '+productRows+': Image filenames must not be empty.');
    if(new Set(local).size!==local.length)throw new Error('Row '+productRows+': The same local image is listed more than once.');
    if(!local.length&&!direct.length)throw new Error('Row '+productRows+': At least one product image is required.');
    if(local.length+direct.length>8)throw new Error('Row '+productRows+': A product can have at most 8 images (local files and image URLs combined).');
    for(const fileName of local){
      if(fileName.length>120||fileName.includes('/')||fileName.includes('\\')||/[\x00-\x1f]/.test(fileName))throw new Error('Row '+productRows+': Image file "'+fileName+'" is invalid.');
      requirements.push({row:productRows,fileName});
    }
    const group=(values.productGroup||'').trim();
    if(!group){ungrouped+=1;continue;}
    if(group.length>100||/[\x00-\x1f]/.test(group))throw new Error('Row '+productRows+': Invalid productGroup.');
    const colour=(values.colourName||'').trim();
    if(!colour)throw new Error('Row '+productRows+': Grouped products need a colourName.');
    const keys=['name','description','brand','department','category','subcategory','deliveryType','price','originalPrice','commissionPercent'];
    const signature=JSON.stringify(keys.map(key=>values[key]||''));
    const groupKey=group.toLocaleLowerCase();
    const prior=groups.get(groupKey);
    if(prior){
      if(prior.signature!==signature)throw new Error('Row '+productRows+': productGroup "'+group+'" has inconsistent product details, prices or commission.');
      if(prior.colours.has(colour.toLocaleLowerCase()))throw new Error('Row '+productRows+': productGroup "'+group+'" repeats colour "'+colour+'".');
      prior.colours.add(colour.toLocaleLowerCase());
    }else groups.set(groupKey,{signature,colours:new Set([colour.toLocaleLowerCase()])});
  }
  if(!productRows)throw new Error('CSV needs at least one product row.');
  if(productRows>100)throw new Error('Upload a maximum of 100 products at a time.');
  return {productRows:ungrouped+groups.size,csvRows:productRows,requirements};
}
function selectedImageMap(files){const map=new Map();for(const file of files||[]){if(map.has(file.name))throw new Error(`More than one selected image is named "${file.name}".`);map.set(file.name,file);}return map;}
async function bulkUploadStoreProducts(){
  const applications=(await api('/api/admin/vendors')).applications.filter(item=>item.status==='ACTIVE');if(!applications.length)throw new Error('There are no active shops available for product import.');
  const values=await formDialog('Bulk upload products',[
    {name:'applicationId',label:'Publish products for',type:'select',required:true,options:applications.map(item=>({value:item.id,label:`${item.shopName} - ${item.ownerName}`}))},
    {name:'csv',label:'Product CSV',type:'file',accept:'.csv,text/csv',required:true,help:'Optional commissionPercent CSV column sets the per-product commission at creation (for example 3). Use imageFile as main.jpg|side.jpg|back.jpg (up to 8 images per colour). Use productGroup to combine multiple colours under one product. The first file is the main image. Keep deliveryType as normal; the site automatically offers Normal Mon-Fri and Normal + Express Sat-Sun for every product.'},
    {name:'imageFiles',label:'Select the local product images referenced by the CSV',type:'file',accept:ADMIN_IMAGE_ACCEPT,multiple:true,previewImages:true,help:'Select ALL local files named in imageFile, including gallery images. Use | to separate filenames in the CSV. Extract ZIP archives before selecting files; images upload before publishing.'},
  ],'Review import');if(!values)return;
  const csvFile=values.csv;if(!(csvFile instanceof File)||!csvFile.size)throw new Error('Choose a CSV file.');if(csvFile.size>1024*1024)throw new Error('CSV must be 1 MB or smaller.');const csvText=await csvFile.text();const plan=csvImageRequirements(csvText);const selected=selectedImageMap(values.imageFiles||[]);const requiredFiles=new Map();
  for(const requirement of plan.requirements){const file=selected.get(requirement.fileName);if(!file)throw new Error(`Row ${requirement.row}: Image file "${requirement.fileName}" was not selected.`);validateAdminImageFile(file,`Row ${requirement.row}: `);requiredFiles.set(requirement.fileName,file);}
  const selectedShop=applications.find(item=>item.id===values.applicationId);const approval=await formDialog(`Publish ${plan.productRows} products to ${selectedShop?.shopName||'selected shop'}?`,[],`Upload images & publish ${plan.productRows}`);if(!approval)return;
  const images={};let uploaded=0;for(const [fileName,file] of requiredFiles){status(`Uploading ${fileName} (${uploaded+1} of ${requiredFiles.size})...`);images[fileName]=(await uploadAdminProductImages([file],uploaded,requiredFiles.size))[0];uploaded+=1;}
  const result=await api('/api/admin/shop-products/bulk',{method:'POST',body:JSON.stringify({applicationId:values.applicationId,csvText,images})});status(`${result.created} products published successfully with ${requiredFiles.size} local image${requiredFiles.size===1?'':'s'}.`);
}
async function createStoreProduct(){
  const applications=(await api('/api/admin/vendors')).applications.filter(item=>item.status==='ACTIVE');if(!applications.length)throw new Error('There are no active shops available for product creation.');
  const values=await formDialog('Add product for local store',[
    {name:'applicationId',label:'Store',type:'select',required:true,options:applications.map(item=>({value:item.id,label:item.shopName}))},
    {name:'name',label:'Product name',required:true,maxLength:140},{name:'description',label:'Product description',type:'textarea',required:true,maxLength:2000},{name:'brand',label:'Brand (optional)',maxLength:100},
    {name:'department',label:'Department',type:'select',required:true,value:'unisex',options:PRODUCT_DEPARTMENTS.map(value=>({value,label:value}))},{name:'category',label:'Category',type:'select',required:true,value:'Clothing & Fashion',options:PRODUCT_CATEGORIES.map(value=>({value,label:value}))},{name:'subcategory',label:'Subcategory (optional; inferred when clear)',maxLength:100},{name:'deliveryType',label:'Delivery schedule',type:'select',required:true,value:'normal',options:DELIVERY_OPTIONS},
    {name:'optionMode',label:'Product options',type:'select',required:true,value:'both',options:PRODUCT_OPTION_MODES,autoCategoryDefault:true,help:'Choose only the options customers actually need. Beauty, electronics, gifts and home products default to single stock; clothing and footwear default to colour + size.'},
    {name:'price',label:'Selling price in rupees',type:'number',required:true,min:1,step:'0.01'},{name:'originalPrice',label:'Original/MRP price in rupees',type:'number',min:1,step:'0.01'},
    {name:'tryAtHomeEnabled',label:'Try at Home offer',type:'select',required:true,value:'false',options:[{value:'false',label:'No'},{value:'true',label:'Yes - customer may try two sizes for Rs 50'}],help:'Enable only when this product has at least two real sizes of the same colour.'},
    {name:'exchangeAvailable',label:'Size exchange',type:'select',required:true,value:'false',options:[{value:'false',label:'No exchange'},{value:'true',label:'Yes - eligible size exchange for Rs 50'}],help:'Enable only when customers can select a replacement size.'},
    {name:'outsideNeemuchDeliveryEnabled',label:'Outside Neemuch delivery requests',type:'select',required:true,value:'false',options:[{value:'false',label:'Disabled - normal Neemuch delivery only'},{value:'true',label:'Enabled - customer requests a delivery quote before payment'}],help:'When enabled, customers outside pincode 458441 cannot buy this product directly. Vibe4You must quote the delivery charge before payment.'},
    {name:'colourVariants',label:'Images, options & stock',type:'colourVariants'},
  ],'Upload images & publish');if(!values)return;
  const price=Number(values.price),originalPrice=Number(values.originalPrice||values.price);if(!Number.isFinite(price)||price<1||!Number.isFinite(originalPrice)||originalPrice<price)throw new Error('Enter valid selling and original prices.');
  const colourVariants=await uploadColourVariantImages(values.colourVariants);
  const payload={applicationId:values.applicationId,name:values.name,description:values.description,brand:values.brand||undefined,department:values.department,category:values.category,subcategory:values.subcategory||undefined,deliveryType:values.deliveryType,pricePaise:Math.round(price*100),originalPricePaise:Math.round(originalPrice*100),colourVariants,attributes:{optionMode:values.optionMode},tryAtHomeEnabled:values.tryAtHomeEnabled==='true',exchangeAvailable:values.exchangeAvailable==='true',outsideNeemuchDeliveryEnabled:values.outsideNeemuchDeliveryEnabled==='true'};
  await api('/api/admin/shop-products',{method:'POST',body:JSON.stringify(payload)});status(`${values.name} published successfully (${productOptionModeLabel(values.optionMode)}).`);
}
 async function editProductCommission(button){
  const item=currentShopProducts.find(product=>product.id===button.dataset.id);
  if(!item)throw new Error('Product not found. Refresh and try again.');
  const isCustom=item.commissionOverrideBasisPoints!==null&&item.commissionOverrideBasisPoints!==undefined;
  const currentBasis=Number(item.commissionBasisPoints??500);
  const values=await formDialog('Product commission — private admin only',[
    {name:'mode',label:'Commission',type:'select',required:true,value:isCustom?'custom':'default',options:[{value:'default',label:'Default (5%)'},{value:'custom',label:'Custom rate for this product'}]},
    {name:'rate',label:'Custom commission (%)',type:'number',required:true,value:(currentBasis/100).toFixed(2),min:0,max:100,step:'0.01',help:'Applies only to this product. Reset to Default (5%) at any time.'},
  ],'Save commission');if(!values)return;
  if(!['default','custom'].includes(values.mode))throw new Error('Choose default or custom commission.');
  const value=Number(values.rate);
  if(values.mode==='custom'&&(!Number.isFinite(value)||value<0||value>100||Math.round(value*100)!==value*100))throw new Error('Enter a commission between 0 and 100 with at most two decimal places.');
  const override=values.mode==='default'?null:Math.round(value*100);
  const effective=override===null?500:override;
  const preview=item.pricePaise+Math.floor((item.pricePaise*effective+5000)/10000);
  if(preview>item.originalPricePaise)throw new Error('Commission would take the customer price above this product’s recorded MRP. Reduce the rate or review the genuine MRP first.');
  await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}/commission`,{method:'PATCH',body:JSON.stringify({commissionBasisPoints:override})});
  status(`Commission saved for ${item.name}: ${(effective/100).toFixed(2)}% (${override===null?'default':'custom'}).`);
 }
 async function editProductIdentifiers(button){
  const item=currentShopProducts.find(product=>product.id===button.dataset.id);
  if(!item)throw new Error('Product not found. Refresh and try again.');
  const values=await formDialog('Barcode and model number — never guess',[
    {name:'gtin',label:'Barcode (GTIN) from the box',type:'text',value:item.gtin||'',help:'8, 12, 13 or 14 digits with a correct check digit. Leave blank if the box has none.'},
    {name:'mpn',label:'Model number (MPN)',type:'text',value:item.mpn||'',help:'Exactly as printed on the product or box. Leave blank if unsure; blank values are not sent to Google.'},
  ],'Save barcode and model');if(!values)return;
  await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}/identifiers`,{method:'PATCH',body:JSON.stringify({gtin:(values.gtin||'').trim()||null,mpn:(values.mpn||'').trim()||null})});
  status(`Barcode and model saved for ${item.name}.`);
 }
async function editStoreProduct(button){
  const item=currentShopProducts.find(product=>product.id===button.dataset.id);if(!item)throw new Error('Product details are no longer available. Refresh and try again.');
  const live=(await api(`/api/admin/inventory?low=0&q=${encodeURIComponent(item.id)}`)).inventory||[];const liveById=new Map(live.map(row=>[row.variantId,Number(row.stock)]));
  const colourSource=(Array.isArray(item.colourVariants)&&item.colourVariants.length?item.colourVariants:[{colourName:item.colourName||'Multi',colourHex:item.colourHex||'',imageUrls:item.imageUrls||[],sizes:item.variants||[]}]).map(colour=>({...colour,sizes:(colour.sizes||[]).map(size=>({...size,inventory:liveById.has(size.id)?liveById.get(size.id):size.inventory}))}));
  const values=await formDialog('Edit product details',[
    {name:'name',label:'Product name',required:true,value:item.name||'',maxLength:140},{name:'description',label:'Description',type:'textarea',required:true,value:item.description||'',maxLength:2000},{name:'brand',label:'Brand (optional)',value:item.brand||'',maxLength:100},
    {name:'department',label:'Department',type:'select',required:true,value:PRODUCT_DEPARTMENTS.includes(item.department)?item.department:'unisex',options:PRODUCT_DEPARTMENTS.map(value=>({value,label:value}))},{name:'category',label:'Category',type:'select',required:true,value:PRODUCT_CATEGORIES.includes(item.category)?item.category:'',options:[{value:'',label:'Choose a current category'},...PRODUCT_CATEGORIES.map(value=>({value,label:value}))]},{name:'subcategory',label:'Subcategory (optional; inferred when clear)',value:item.subcategory||item.attributes?.subcategory||'',maxLength:100},{name:'deliveryType',label:'Delivery schedule',type:'select',required:true,value:'normal',options:DELIVERY_OPTIONS},
    {name:'optionMode',label:'Product options',type:'select',required:true,value:inferProductOptionMode(item),options:PRODUCT_OPTION_MODES,help:'Use Single stock when size/colour do not apply; Size / volume for perfume volumes; Colour / shade for cosmetics such as foundation.'},
    {name:'price',label:'Selling price in rupees',type:'number',required:true,value:(item.pricePaise/100).toFixed(2),min:1,step:'0.01'},{name:'original',label:'Original/MRP price in rupees',type:'number',required:true,value:(item.originalPricePaise/100).toFixed(2),min:1,step:'0.01'},
    {name:'tryAtHomeEnabled',label:'Try at Home offer',type:'select',required:true,value:item.tryAtHomeEnabled===true?'true':'false',options:[{value:'false',label:'No'},{value:'true',label:'Yes - customer may try two sizes for Rs 50'}],help:'Requires at least two different sizes for the same colour.'},
    {name:'exchangeAvailable',label:'Size exchange',type:'select',required:true,value:item.exchangeAvailable===true?'true':'false',options:[{value:'false',label:'No exchange'},{value:'true',label:'Yes - eligible size exchange for Rs 50'}],help:'The customer chooses another available size after delivery.'},
    {name:'outsideNeemuchDeliveryEnabled',label:'Outside Neemuch delivery requests',type:'select',required:true,value:item.outsideNeemuchDeliveryEnabled===true?'true':'false',options:[{value:'false',label:'Disabled - normal Neemuch delivery only'},{value:'true',label:'Enabled - customer requests a delivery quote before payment'}],help:'Admin changes take effect immediately after save. Customers outside 458441 must request delivery and wait for Vibe4You to quote the delivery charge.'},
    {name:'colourVariants',label:'Images, options & stock',type:'colourVariants',value:colourSource},
  ],'Save all changes');if(!values)return;
  const price=Number(values.price),original=Number(values.original);if(!Number.isFinite(price)||price<1||!Number.isFinite(original)||original<price)throw new Error('Enter valid selling and original prices.');
  const colourVariants=await uploadColourVariantImages(values.colourVariants);
  const payload={name:values.name,description:values.description,brand:values.brand||undefined,department:values.department,category:values.category,subcategory:values.subcategory||undefined,deliveryType:values.deliveryType,pricePaise:Math.round(price*100),originalPricePaise:Math.round(original*100),colourVariants,attributes:{...(item.attributes||{}),optionMode:values.optionMode},tryAtHomeEnabled:values.tryAtHomeEnabled==='true',exchangeAvailable:values.exchangeAvailable==='true',outsideNeemuchDeliveryEnabled:values.outsideNeemuchDeliveryEnabled==='true'};
  const wasPublished=item.status==='PUBLISHED';let unpublished=false,updatedProduct=null;
  try{if(wasPublished){await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}`,{method:'PATCH',body:JSON.stringify({status:'APPROVED'})});unpublished=true;}const result=await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}/details`,{method:'PATCH',body:JSON.stringify(payload)});updatedProduct=result.product;if(wasPublished){await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}`,{method:'PATCH',body:JSON.stringify({status:'PUBLISHED'})});unpublished=false;}}catch(cause){if(unpublished){try{await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}`,{method:'PATCH',body:JSON.stringify({status:'PUBLISHED'})});}catch{}}throw cause;}
  if(wasPublished&&updatedProduct){const current=(await api(`/api/admin/inventory?low=0&q=${encodeURIComponent(item.id)}`)).inventory||[];for(const variant of updatedProduct.variants||[]){const row=current.find(record=>record.variantId===variant.id);if(!row)throw new Error(`Inventory row ${variant.id} is unavailable after product update.`);const delta=Number(variant.inventory)-Number(row.stock);if(delta)await api(`/api/admin/inventory/${encodeURIComponent(variant.id)}`,{method:'PATCH',body:JSON.stringify({delta})});}}
  status(`Product details, images, options and stock updated (${productOptionModeLabel(values.optionMode)}).`);
}
async function toggleOutsideNeemuchDelivery(button){
  const item=currentShopProducts.find(product=>product.id===button.dataset.id);if(!item)throw new Error('Product details are no longer available. Refresh and try again.');
  const enable=item.outsideNeemuchDeliveryEnabled!==true;
  const values=await formDialog(enable?'Enable outside Neemuch delivery':'Disable outside Neemuch delivery',[
    {name:'confirmation',label:'Confirm action',type:'select',required:true,value:'',options:[{value:'',label:'Choose confirmation'},{value:'confirm',label:enable?'Yes - enable delivery requests outside 458441':'Yes - disable new outside-Neemuch delivery requests'}],help:enable?'Customers outside 458441 will request a quote first. Vibe4You admin will set the delivery charge before payment.':'Existing paid orders remain unchanged. New outside-Neemuch delivery requests will be blocked for this product.'},
  ],enable?'Enable Outside Delivery':'Disable Outside Delivery');
  if(!values||values.confirmation!=='confirm')return;
  await api(`/api/admin/shop-products/${encodeURIComponent(item.id)}/details`,{method:'PATCH',body:JSON.stringify({outsideNeemuchDeliveryEnabled:enable})});
  status(enable?'Outside Neemuch delivery requests enabled for this product.':'Outside Neemuch delivery requests disabled for this product.');
}
async function reasonFor(title){const values=await formDialog(title,[{name:'reason',label:'Reason',type:'textarea',required:true,maxLength:1000}],'Continue');return values?.reason||null;}
async function codCollectionMethodFor(){
  const values=await formDialog('Mark COD balance as paid',[{name:'collectionMethod',label:'Remaining money was actually collected via',type:'select',required:true,options:[{value:'cash',label:'Cash'},{value:'upi_at_delivery',label:'UPI at delivery'}]}],'Mark as Paid');
  return values?.collectionMethod||null;
}
async function lateFeeCollectionMethodFor(){
  const values=await formDialog('Collect Try at Home late fee',[{name:'collectionMethod',label:'Rs 50 was actually collected via',type:'select',required:true,options:[{value:'cash',label:'Cash'},{value:'upi_at_delivery',label:'UPI at delivery'}]}],'Mark Late Fee Paid');
  return values?.collectionMethod||null;
}
async function feeCollectionMethodFor(title){
  const values=await formDialog(title,[{name:'collectionMethod',label:'Rs 50 was actually collected via',type:'select',required:true,options:[{value:'cash',label:'Cash'},{value:'upi_at_delivery',label:'UPI at delivery'}]}],'Mark Fee Paid');
  return values?.collectionMethod||null;
}
async function cancellationReasonFor(summary=[],title='Cancel order',submitLabel='Cancel Order'){
  const options=['Product unavailable','Size/color unavailable','Store unable to fulfil','Customer requested cancellation','Duplicate order','Delivery not serviceable','Other'].map(value=>({value,label:value}));
  const values=await formDialog(title,[...(summary.length?[noteField(summary)]:[]),{name:'reasonType',label:'Cancellation reason',type:'select',required:true,options},{name:'details',label:'Additional details (required for Other)',type:'textarea',maxLength:500}],submitLabel);
  if(!values)return null;
  const type=String(values.reasonType||'').trim(),details=String(values.details||'').trim();
  if(type==='Other'&&!details)throw new Error('Enter the cancellation reason in Additional details.');
  return details&&type!=='Other'?`${type}: ${details}`:(details||type);
}
async function refundCancellationReasonFor(order){
  const options=['Product unavailable','Size/color unavailable','Store unable to fulfil','Customer requested cancellation','Duplicate order','Delivery not serviceable','Other'].map(value=>({value,label:value}));
  const codAdvance=order?.paymentMethod==='cod'&&order?.codAdvancePaid===true;
  const amount=Number(codAdvance?order?.codAdvanceAmount:order?.grandTotal||0);
  const paymentMethod=codAdvance?'COD booking':String(order?.paymentMethod||'online').toUpperCase();
  const amountText=rupeesText(amount); // exact, the same figure as the summary above the form
  const values=await formDialog(`Refund ₹${amountText} and cancel order`,[
    noteField(moneySummaryLines(order,'razorpay')),
    {name:'reasonType',label:'Cancellation reason',type:'select',required:true,options},
    {name:'details',label:'Additional details (required for Other)',type:'textarea',maxLength:500},
    {name:'refundConfirmation',label:`Confirm full refund of ₹${amountText} to the original ${paymentMethod} payment`,type:'select',required:true,value:'',options:[
      {value:'',label:'Choose confirmation'},
      {value:'confirm',label:`Yes - initiate full ₹${amountText} Razorpay refund`},
    ],help:'This sends a real refund request to Razorpay. Fulfillment stays blocked until the signed refund.processed webhook confirms the refund.'},
  ],`Refund ₹${amountText} & Cancel`);
  if(!values)return null;
  const type=String(values.reasonType||'').trim(),details=String(values.details||'').trim();
  if(type==='Other'&&!details)throw new Error('Enter the cancellation reason in Additional details.');
  if(values.refundConfirmation!=='confirm')throw new Error('Confirm the full refund before continuing.');
  return details&&type!=='Other'?`${type}: ${details}`:(details||type);
}
async function inventoryAdjustment(){const values=await formDialog('Adjust inventory',[{name:'delta',label:'Stock adjustment (for example 5 or -2)',type:'number',required:true,step:'1'}],'Apply adjustment');if(!values)return null;const delta=Number(values.delta);if(!Number.isSafeInteger(delta))throw new Error('Enter a whole-number stock adjustment.');return delta;}
async function quoteOutsideDelivery(request){
  const current=request.quote||{};
  const values=await formDialog('Send outside-Neemuch delivery quote',[
    {name:'rateType',label:'Delivery rates',type:'select',required:true,options:[{value:'standard',label:'Standard: Prepaid ₹100 / COD ₹150'},{value:'custom',label:'Custom: set Prepaid and COD charges'}],value:current.rateType||'standard'},
    {name:'deliveryFee',label:'Custom Prepaid delivery charge (Rs, if Custom selected)',type:'number',min:1,max:10000,step:'1',value:current.rateType==='custom'?current.deliveryFee:''},
    {name:'codDeliveryFee',label:'Custom COD delivery charge (Rs, if Custom selected)',type:'number',min:1,max:10000,step:'1',value:current.rateType==='custom'&&Number.isInteger(current.codDeliveryFee)?current.codDeliveryFee:''},
    {name:'estimatedDelivery',label:'Estimated delivery time - Prepaid',maxLength:120,value:current.estimatedDelivery||'',placeholder:'Example: 2 or 3-5 business days',help:'You can enter just a number of days (for example 2), or a range such as 3-5 business days.'},
    {name:'codEstimatedDelivery',label:'Estimated delivery time - COD',maxLength:120,value:current.codEstimatedDelivery||'',placeholder:'Example: 4 or 5-7 business days',help:'Optional. If you leave it empty, COD shows the Prepaid time.'},
    {name:'note',label:'Message to customer (optional)',type:'textarea',maxLength:500,value:current.note||''},
  ],'Send Payment Request');
  if(!values)return false;
  const custom=values.rateType==='custom';
  const fee=custom?Number(values.deliveryFee):undefined,codFee=custom?Number(values.codDeliveryFee):undefined;
  if(custom&&(!Number.isSafeInteger(fee)||fee<1||fee>10000))throw new Error('Enter a whole-number Prepaid delivery charge between Rs 1 and Rs 10,000.');
  if(custom&&(!Number.isSafeInteger(codFee)||codFee<1||codFee>10000))throw new Error('Enter a whole-number COD delivery charge between Rs 1 and Rs 10,000.');
  const sent=await api(`/api/admin/outside-delivery-requests/${encodeURIComponent(request.id)}/quote`,{method:'PATCH',body:JSON.stringify({rateType:values.rateType,deliveryFee:fee,codDeliveryFee:codFee,estimatedDelivery:String(values.estimatedDelivery||'').trim(),codEstimatedDelivery:String(values.codEstimatedDelivery||'').trim(),note:String(values.note||'').trim()})});
  const devices=Number(sent?.request?.alertDevices)||0;
  status('Delivery quote confirmed. The customer can choose Prepaid or COD from Delivery Requests. '+(devices
    ?`A notification is being sent to ${devices===1?'their device':devices+' of their devices'}.`
    :'They have not turned on notifications, so please call or message them.'));
  return true;
}
async function rejectOutsideDelivery(request){
  const reason=await reasonFor('Why can this outside-Neemuch delivery request not be fulfilled?');if(!reason)return false;
  await api(`/api/admin/outside-delivery-requests/${encodeURIComponent(request.id)}/reject`,{method:'PATCH',body:JSON.stringify({reason})});
  status('Outside delivery request rejected and the reason is visible to the customer.');
  return true;
}
function externalRefundMethodLabel(value){return ({upi:'UPI',bank_transfer:'bank transfer',cash:'cash'})[value]||String(value||'-');}
function canRefundExternalOrder(order){return Boolean(order.externalPayment)&&!order.externalRefund&&['paid','refunded'].includes(order.paymentStatus)&&order.fulfillmentRequired!==false&&['payment_review_required','placed','confirmed','preparing','packed','out_for_delivery'].includes(order.status);}
async function recordExternalRefund(order){
  const paise=Number(order.paymentSummary?.paidPaise??order.externalPayment?.amountPaise),amount=paise/100;
  if(!Number.isSafeInteger(amount)||amount<=0)throw new Error('This order has no valid paid amount. Refresh the page.');
  const requested=order.cancellationRequest;
  if(order.status==='out_for_delivery'&&requested&&Number(requested.feeDue||0)>0&&requested.feePaid!==true)throw new Error(`Collect the Rs ${requested.feeDue} cancellation fee first, using the button on this order.`);
  const dateParts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(part=>[part.type,part.value]));
  const today=`${dateParts.year}-${dateParts.month}-${dateParts.day}`;
  const options=['Product unavailable','Size/color unavailable','Store unable to fulfil','Customer requested cancellation','Duplicate order','Delivery not serviceable','Other'].map(value=>({value,label:value}));
  const values=await formDialog(`Refund ₹${amount} and cancel order`,[
    noteField(moneySummaryLines(order,'external')),
    {name:'reasonType',label:'Cancellation reason (the customer will see this)',type:'select',required:true,options,value:order.cancellationRequest?.status==='requested'?'Customer requested cancellation':options[0].value},
    {name:'details',label:'Additional details (required for Other)',type:'textarea',maxLength:450},
    {name:'method',label:'How did you return the money?',type:'select',required:true,value:order.externalPayment.method,options:[{value:'upi',label:'UPI'},{value:'bank_transfer',label:'Bank transfer'},{value:'cash',label:'Cash'}]},
    {name:'refundDate',label:'Date the money was returned',type:'date',required:true,value:today,min:[order.externalPayment.paymentDate,...(order.paymentSummary?.balancePayments||[]).map(row=>row.paymentDate)].sort().pop(),max:today},
    {name:'reference',label:'Refund UPI UTR / bank transaction ID / cash receipt ID',required:true,minLength:6,maxLength:50,help:'Letters, numbers and - only. For UPI or bank transfer, enter the ID of the refund, not of the original payment.'},
    {name:'confirmation',label:`I have already returned the full ₹${amount} to the customer`,type:'select',required:true,value:'',options:[{value:'',label:'Choose confirmation'},{value:'sent',label:`Yes, ₹${amount} has been returned`}],help:'This does not send any money. It records your refund, cancels the order and returns the stock. It cannot be undone.'},
  ],'Record Refund & Cancel');
  if(!values)return false;
  const type=String(values.reasonType||'').trim(),details=String(values.details||'').trim();
  if(type==='Other'&&!details)throw new Error('Enter the cancellation reason in Additional details.');
  if(values.confirmation!=='sent')throw new Error('Return the money first, then confirm it here.');
  const reason=details&&type!=='Other'?`${type}: ${details}`:(details||type);
  let result;
  try{result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/external-refund-cancel`,{method:'PATCH',body:JSON.stringify({method:values.method,amount,refundDate:values.refundDate,reference:String(values.reference||'').trim(),reason,refundSent:true})});}
  // a colleague may have changed the order meanwhile: show it as it is now, then the reason for the refusal
  catch(cause){await loadTab(activeTab);throw cause;}
  status(result.idempotent?`The refund was already recorded for ${order.id}.`:`Refund recorded. ${order.id} is cancelled and the customer can see the reason.`);
  return true;
}
async function confirmOutsideDeliveryPayment(request){
  const amount=Number(request.quote?.grandTotal);
  if(!Number.isSafeInteger(amount)||amount<=0)throw new Error('Confirm a delivery quote before recording payment.');
  const dateParts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(part=>[part.type,part.value]));
  const values=await formDialog(`Verify external payment for ${request.id}`,[
    {name:'method',label:'Payment method',type:'select',required:true,options:[{value:'upi',label:'UPI / direct QR'},{value:'bank_transfer',label:'Bank transfer'},{value:'cash',label:'Cash'}]},
    {name:'amount',label:'Exact amount received (Rs)',type:'number',required:true,min:amount,max:amount,step:'1',value:amount,help:'Must match the confirmed product and delivery total.'},
    {name:'paymentDate',label:'Actual payment date',type:'date',required:true,value:`${dateParts.year}-${dateParts.month}-${dateParts.day}`},
    {name:'reference',label:'UPI UTR / bank transaction ID / unique cash receipt ID',required:true,minLength:6,maxLength:50,help:'The same reference cannot be used for another order.'},
    {name:'verification',label:'I checked the actual bank credit or cash received',type:'select',required:true,options:[{value:'',label:'Choose verification'},{value:'verified',label:'Yes, credit or cash is verified'}],help:'A customer screenshot or UTR alone is not proof of payment.'},
  ],'Verify & Confirm Paid Order');
  if(!values)return false;
  if(values.verification!=='verified')throw new Error('Check the actual credit before confirming payment.');
  const received=Number(values.amount);
  if(!Number.isSafeInteger(received)||received!==amount)throw new Error('Received amount must match the confirmed quote.');
  const result=await api(`/api/admin/outside-delivery-requests/${encodeURIComponent(request.id)}/external-payment`,{method:'PATCH',body:JSON.stringify({method:values.method,amount:received,paymentDate:values.paymentDate,reference:String(values.reference||'').trim(),bankCreditVerified:true})});
  status(`${result.idempotent?'Already recorded':'External payment recorded'} on order ${result.order.id}. ${result.order.status==='payment_review_required'?'Stock needs manual review.':''}`);
  return true;
}
async function linkManualOrderAccount(order,unlink=false){
  if(unlink){
    if(!confirm('Unlink this order from the customer account? Automatic claiming will stay blocked until an admin links it again.'))return false;
    await api(`/api/admin/orders/${encodeURIComponent(order.id)}/customer-account`,{method:'PATCH',body:JSON.stringify({customerId:null})});
    status('Customer account unlinked.');return true;
  }
  const result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/customer-accounts`);
  if(!result.accounts.length){status(`No customer account matches ${result.phone}.`);return false;}
  const values=await formDialog('Link to customer account',[
    {name:'customerId',label:`Matching accounts for ${result.phone}`,type:'select',required:true,options:result.accounts.map(account=>({value:account.id,label:`${account.name||'Customer'} | ${account.id} | ${account.phoneVerified?'OTP verified':'Phone not OTP verified - admin confirmation required'}`}))},
    {name:'confirmLink',label:'Confirm that this order belongs to the selected customer',type:'select',required:true,options:[{value:'',label:'Choose confirmation'},{value:'yes',label:'I confirm this customer owns the order'}]},
  ],'Confirm link');
  if(!values||values.confirmLink!=='yes')return false;
  await api(`/api/admin/orders/${encodeURIComponent(order.id)}/customer-account`,{method:'PATCH',body:JSON.stringify({customerId:values.customerId})});
  status('Order linked to customer account.');return true;
}
async function createManualOrder(){
  const area=await formDialog('Create manual order',[
    {name:'area',label:'Where is it delivered?',type:'select',required:true,fullWidth:true,options:[
      {value:'local',label:'Neemuch (our own delivery)'},{value:'outside',label:'Outside Neemuch (courier)'}]},
  ],'Continue');
  if(!area)return false;
  const outside=area.area==='outside';
  const snapshot=await api('/api/admin/inventory');
  const options=(snapshot.inventory||[]).filter(item=>item.stock>0&&item.gstHidden!==true&&(!outside||item.outsideDelivery===true)).map(item=>({
    value:`${item.productId}|${item.variantId}`,
    label:`${item.productName} · ${item.colour||''} ${item.size||''} · ${item.stock} in stock`,
  }));
  if(!options.length)throw new Error(outside?'No product with stock is marked for delivery outside Neemuch.':'No products with stock are available.');
  const values=await formDialog(outside?'Manual order: outside Neemuch':'Manual order: Neemuch',[
    {name:'source',label:'Order received through',type:'select',required:true,options:[{value:'whatsapp',label:'WhatsApp'},{value:'phone',label:'Phone'},{value:'instagram',label:'Instagram'},{value:'in_person',label:'In person'}]},
    {name:'product',label:'Product and option',type:'select',required:true,options},
    {name:'quantity',label:'Quantity',type:'number',required:true,min:1,max:10,step:1,value:1},
    {name:'customerId',label:'Registered customer ID (optional)',help:'Leave blank to match an OTP-verified account automatically. Entering an ID confirms that this account owns the order.'},
    {name:'name',label:'Customer name',required:true,maxLength:80},
    {name:'phone',label:'Customer phone',required:true,maxLength:16},
    {name:'street',label:'Street address',required:true,maxLength:200},
    {name:'city',label:'City',required:true,value:outside?'':'Neemuch',maxLength:80},
    ...(outside?[{name:'state',label:'State (full name, for example Rajasthan)',required:true,maxLength:80}]:[]),
    {name:'pincode',label:'Delivery PIN',required:true,minLength:6,maxLength:6},
    ...(outside?[{name:'deliveryFee',label:'Courier charge (Rs)',type:'number',required:true,min:1,max:10000,step:1,
      help:'The amount agreed with the customer. It is added to the product price.'}]:[
    {name:'latitude',label:'Latitude (if delivery zone requires a map pin)',type:'number',step:'any'},
    {name:'longitude',label:'Longitude (if delivery zone requires a map pin)',type:'number',step:'any'}]),
  ],'Create Unpaid Order');
  if(!values)return false;
  const [productId,variantId]=String(values.product||'').split('|');
  const quantity=Number(values.quantity);
  if(!productId||!variantId||!Number.isSafeInteger(quantity)||quantity<1||quantity>10)throw new Error('Choose a valid product and quantity.');
  const normalized=await api('/api/admin/normalize-phone',{method:'POST',body:JSON.stringify({phone:String(values.phone||'')})});
  const address={name:String(values.name||'').trim(),phone:normalized.phone,street:String(values.street||'').trim(),city:String(values.city||'').trim(),state:outside?String(values.state||'').trim():'Madhya Pradesh',pincode:String(values.pincode||'').trim()};
  if(!outside&&(values.latitude!==''||values.longitude!=='')){
    if(values.latitude===''||values.longitude==='')throw new Error('Enter both map coordinates.');
    address.latitude=Number(values.latitude);address.longitude=Number(values.longitude);
  }
  const body={items:[{productId,variantId,quantity}],address,deliveryMethod:outside?'outstation':'standard',source:values.source,clientKey:crypto.randomUUID()};
  if(outside)body.deliveryFee=Number(values.deliveryFee);
  if(String(values.customerId||'').trim())body.customerId=String(values.customerId).trim();
  const result=await api('/api/admin/manual-orders',{method:'POST',body:JSON.stringify(body)});
  status(`Unpaid manual order ${result.order.id} created for Rs ${result.order.grandTotal}. Verify the actual payment before marking it paid.`);
  return true;
}
async function cashfreeRefundAction(action,button){
  const order=currentOrders.find(item=>item.id===button.dataset.id);
  if(!order)throw new Error('Order details are no longer available. Refresh and try again.');
  const patch=body=>api('/api/admin/orders/'+encodeURIComponent(order.id)+'/cashfree-refund',{method:'PATCH',body:JSON.stringify(body)});
  if(action==='cashfree-payment-check'){
    const verified=await patch({action:'verify'});
    const needsReview=verified.order&&['payment_review_required','cancelled'].includes(verified.order.status);
    status(verified.status==='refunded'?'Cashfree confirms the payment and it has already been refunded.':verified.status==='success'?(needsReview?'Cashfree confirms the payment, but this order needs your attention (no stock, or it was cancelled). See the payment alert and refund or fulfil it.':'Cashfree confirms the payment. The order has been updated.'):verified.status==='failed'?'Cashfree reports no completed payment for this order.':'Cashfree has not received a payment for this order yet. Check again later.');
    return true;
  }
  if(action==='cashfree-refund-check'){
    const checked=await patch({action:'reconcile'});
    status(checked.status==='processed'?'Cashfree confirmed the refund. The order is refunded and cancelled.':'Cashfree reports the refund as '+checked.status+'. The order has not been changed yet.');
    return true;
  }
  const values=await formDialog('Refund order '+order.id+' through Cashfree',[
    noteField(moneySummaryLines(order,'cashfree')),
    {name:'reason',label:'Cancellation reason (the customer will see this)',required:true,minLength:3,maxLength:500,help:'This sends the full amount of Rs '+order.grandTotal+' back to the customer through Cashfree. The order is cancelled and its stock released only after Cashfree confirms the refund.'},
    {name:'confirmation',label:'Type REFUND to confirm',required:true},
  ],'Refund via Cashfree');
  if(!values)return false;
  if(values.confirmation!=='REFUND')throw new Error('Confirmation did not match. Nothing was refunded.');
  const result=await patch({action:'initiate',reason:String(values.reason||'').trim()});
  status(result.status==='processed'?'Cashfree confirmed the refund. The order is refunded and cancelled.':result.status==='failed'?'Cashfree did not accept the refund (cancelled or rejected). Nothing was refunded and the order is still paid. You can try the refund again.':'Refund submitted to Cashfree and still processing. Use Check Cashfree refund status until it completes.');
  return true;
}
const SHIPPABLE_ORDER_STATUSES=['placed','confirmed','preparing','packed'];
function canEditOrderAddress(order){return SHIPPABLE_ORDER_STATUSES.includes(order.status)&&order.fulfillmentRequired!==false&&order.isPaymentTestOrder!==true&&order.paymentStatus!=='refunded'&&!order.externalRefund&&!activeRefundRequest(order);}
function addressDialogFields(address={}){
  return [
    {name:'name',label:'Name',required:true,maxLength:80,value:address.name||''},
    {name:'phone',label:'Phone',required:true,maxLength:16,value:address.phone||''},
    {name:'alternatePhone',label:'Alternate phone (optional)',maxLength:16,value:address.alternatePhone||''},
    {name:'street',label:'Street address',required:true,maxLength:200,value:address.street||'',fullWidth:true},
    {name:'city',label:'City',required:true,maxLength:80,value:address.city||''},
    {name:'state',label:'State (full name)',required:true,maxLength:80,value:address.state||''},
    {name:'pincode',label:'PIN code',required:true,minLength:6,maxLength:6,value:address.pincode||''},
    {name:'latitude',label:'Latitude (optional; needed for a map delivery zone)',type:'number',step:'any',value:'',
     help:address.latitude!=null&&address.longitude!=null?`Saved map pin: ${address.latitude}, ${address.longitude}. Left empty, it is kept only while street, city, state and PIN stay the same; otherwise it is removed.`:''},
    {name:'longitude',label:'Longitude (optional)',type:'number',step:'any',value:''},
  ];
}
function addressFromDialog(values){
  const address={};
  for(const key of ['name','phone','street','city','state','pincode'])address[key]=String(values[key]||'').trim();
  const alternate=String(values.alternatePhone||'').trim();if(alternate)address.alternatePhone=alternate;
  const latitude=String(values.latitude??'').trim(),longitude=String(values.longitude??'').trim();
  if(latitude||longitude){
    if(!latitude||!longitude)throw new Error('Enter both map coordinates, or leave both empty. Nothing was changed.');
    address.latitude=Number(latitude);address.longitude=Number(longitude);
  }
  return address;
}
// ---- One Edit: the product (or only its price) and the delivery address, saved together with ONE reason. ----
// The server works out every price and every total; this page only asks and shows. Money recorded later (a balance
// payment, a return to the customer) is a separate entry and the first payment record is never edited.
const paiseText=value=>rupeesText(Number(value||0)/100);
const pendingPaiseOf=order=>Number(order?.paymentSummary?.pendingPaise??order?.pendingPaise??0);
const toReturnPaiseOf=order=>Number(order?.paymentSummary?.toReturnPaise||0);
const returnablePaiseOf=order=>Number(order?.paymentSummary?.returnablePaise||0);
const PAY_METHODS=[{value:'upi',label:'UPI / direct QR'},{value:'bank_transfer',label:'Bank transfer'},{value:'cash',label:'Cash'}];
function istToday(){
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(part=>[part.type,part.value]));
  return `${parts.year}-${parts.month}-${parts.day}`;
}
// "₹100 pending" / "₹195 to return" beside the total; empty for an order nobody repriced.
// The payment badge: never plain "paid" while part of the new total is still unpaid.
function paymentBadge(order){
  if(order.status!=='cancelled'&&order.paymentStatus==='paid'&&pendingPaiseOf(order)>0)return '<span class="status-badge tone-amber">part paid</span>';
  return statusBadge(order.paymentStatus);
}
function balanceBadge(order){
  const owed=pendingPaiseOf(order),back=toReturnPaiseOf(order);
  if(order.status==='cancelled')return '';
  if(owed>0)return `<span class="status-badge tone-amber">₹${escapeText(paiseText(owed))} pending</span>`;
  if(back>0)return `<span class="status-badge tone-red">₹${escapeText(paiseText(back))} to return</span>`;
  return '';
}
function moneyBalanceMarkup(order){
  const money=order.paymentSummary;
  if(!money||order.status==='cancelled')return '';
  const methodWords={cash:'cash',upi:'UPI',bank_transfer:'bank transfer'};
  const rows=[...(money.balancePayments||[]).map(row=>`Received ₹${paiseText(row.amountPaise)} by ${methodWords[row.method]||row.method} on ${row.paymentDate} (${row.reference})`),
    ...(money.customerReturns||[]).map(row=>`Returned ₹${paiseText(row.amountPaise)} by ${methodWords[row.method]||row.method} on ${row.returnDate} (${row.reference})`)];
  const state=money.pendingPaise>0?`<strong>₹${escapeText(paiseText(money.pendingPaise))} pending</strong>`:money.toReturnPaise>0?`<strong>₹${escapeText(paiseText(money.toReturnPaise))} to return to the customer</strong>`:'<strong>Fully paid</strong>';
  return `<div class="order-cancellation balance-summary"><strong>Payment</strong><span>Total ₹${escapeText(paiseText(money.totalPaise))} · paid ₹${escapeText(paiseText(money.paidPaise))} · ${state}</span>${rows.map(row=>`<small>${escapeText(row)}</small>`).join('')}</div>`;
}
function moneyBalanceButtons(order){
  if(order.status==='cancelled'||order.paymentStatus==='refunded')return '';
  const id=escapeText(order.id);
  return `${pendingPaiseOf(order)>0?`<button class="success" data-action="record-balance-payment" data-id="${id}">Record pending payment</button>`:''}${returnablePaiseOf(order)>0?`<button class="success" data-action="record-customer-return" data-id="${id}">${toReturnPaiseOf(order)>0?'Record return to customer':'Record balance payment given back'}</button>`:''}`;
}
function paymentDialogFields(limitRupees,dateName,dateLabel,confirmLabel){
  return [
    {name:'method',label:'Method',type:'select',required:true,options:PAY_METHODS},
    {name:'amount',label:'Amount (whole rupees)',type:'number',required:true,min:1,max:limitRupees,step:1,value:limitRupees},
    {name:dateName,label:dateLabel,type:'date',required:true,value:istToday(),max:istToday()},
    {name:'reference',label:'UTR / bank transaction ID / unique cash receipt ID',required:true,minLength:6,maxLength:50},
    {name:'checked',label:confirmLabel,type:'select',required:true,options:[{value:'',label:'Choose...'},{value:'yes',label:'Yes'}]},
  ];
}
function receiptFromDialog(values,limitRupees){
  const amount=Number(values.amount);
  if(values.checked!=='yes')throw new Error('Confirm the money first. Nothing was changed.');
  if(!Number.isInteger(amount)||amount<1||amount>limitRupees)throw new Error(`Enter a whole amount from 1 to ${limitRupees}. Nothing was changed.`);
  return {method:values.method,amount,reference:String(values.reference||'').trim()};
}
async function recordBalancePayment(orderId){
  const order=(await api(`/api/admin/orders/${encodeURIComponent(orderId)}`)).order;
  const owed=pendingPaiseOf(order)/100;
  if(!(owed>0))throw new Error('This order has no pending balance. Refresh the page.');
  const values=await formDialog(`Record pending payment for ${order.id}`,[
    noteField([`Pending: Rs ${rupeesText(owed)} of the new total Rs ${rupeesText(order.grandTotal)}.`,'It is saved as a separate payment. The first payment record is not changed.']),
    ...paymentDialogFields(owed,'paymentDate','Actual payment date','I checked that the money really arrived (bank credit or cash in hand)'),
  ],'Record payment');
  if(!values)return false;
  const receipt=receiptFromDialog(values,owed);
  const result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/balance-payments`,{method:'POST',body:JSON.stringify({method:receipt.method,amount:receipt.amount,paymentDate:values.paymentDate,reference:receipt.reference,bankCreditVerified:true})});
  status(`${result.idempotent?'Already recorded':'Payment of Rs '+receipt.amount+' recorded'} on ${order.id}. ${result.pendingPaise>0?'Rs '+paiseText(result.pendingPaise)+' still pending.':'Nothing is pending now.'}${result.auditRecorded===false?' Warning: the audit log entry could not be saved.':''}`);
  return true;
}
async function recordCustomerReturn(orderId){
  const order=(await api(`/api/admin/orders/${encodeURIComponent(orderId)}`)).order;
  const owed=returnablePaiseOf(order)/100;
  if(!(owed>0))throw new Error('Nothing is to be returned on this order. Refresh the page.');
  const values=await formDialog(`Record return to the customer for ${order.id}`,[
    noteField([toReturnPaiseOf(order)>0?`To return: Rs ${rupeesText(owed)} (the price went down after payment).`:`Balance payment to give back: Rs ${rupeesText(owed)}. Record it here after you give it back, then refund the gateway payment or cancel the order.`,'Send the money yourself first. This only records it; nothing is sent from here.']),
    ...paymentDialogFields(owed,'returnDate','Date you sent it','I have already sent this money to the customer'),
  ],'Record return');
  if(!values)return false;
  const receipt=receiptFromDialog(values,owed);
  const result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/customer-returns`,{method:'POST',body:JSON.stringify({method:receipt.method,amount:receipt.amount,returnDate:values.returnDate,reference:receipt.reference,moneySent:true})});
  status(`${result.idempotent?'Already recorded':'Return of Rs '+receipt.amount+' recorded'} on ${order.id}. ${result.toReturnPaise>0?'Rs '+paiseText(result.toReturnPaise)+' still to return.':'Nothing is left to return.'}${result.auditRecorded===false?' Warning: the audit log entry could not be saved.':''}`);
  return true;
}
async function orderForChange(orderId){
  const order=(await api(`/api/admin/orders/${encodeURIComponent(orderId)}`)).order;
  if(!canEditOrderAddress(order))throw new Error('This order can no longer be changed (it is shipped, delivered, cancelled or being refunded). Refresh the page.');
  return order;
}
function editableLines(order){
  return (order.items||[]).map((item,line)=>({...item,line})).filter(item=>item.variantId&&!item.tryAtHome);
}
const lineName=item=>[item.productName||item.productId,item.colourName,item.size].filter(Boolean).join(' · ')+` (quantity ${item.quantity})`;
// The first screen: both sections of the form. `previous` refills it after a mistake.
function askEdit(order,previous){
  const lines=editableLines(order),first=lines[0];
  const money=order.paymentSummary;
  const state=order.paymentMethod==='cod'?`Cash on delivery: Rs ${rupeesText(order.codAmountDue||order.grandTotal)} to collect`:money?`Total Rs ${paiseText(money.totalPaise)} · paid Rs ${paiseText(money.paidPaise)}${money.pendingPaise>0?` · Rs ${paiseText(money.pendingPaise)} pending`:money.toReturnPaise>0?` · Rs ${paiseText(money.toReturnPaise)} to return`:''}`:`Total Rs ${rupeesText(order.grandTotal)} (paid)`;
  const openRequest=order.cancellationRequest?.status==='requested';
  const owedBack=toReturnPaiseOf(order)>0;
  const keep=previous||{};
  const productModes=[{value:'keep',label:'Keep this product'},
    {value:'change',label:'Change to another product (new price applies)'},
    {value:'reprice',label:'Update to current price (same product, no stock moves)'}];
  const fields=[
    noteField([`Order ${order.id}`,state]),
    noteField(['PRODUCT',first?`Now: ${lineName(first)} at Rs ${rupeesText(first.unitPrice)}`:'This order has no product that can be changed here.',
      ...(openRequest?['The customer asked to cancel: the product cannot be changed until that request is closed.']:[]),
      ...(owedBack?[`Rs ${paiseText(toReturnPaiseOf(order))} is still to be returned to the customer: record that return before changing the product or price.`]:[])]),
    ...(lines.length>1?[{name:'line',label:'Product line',type:'select',fullWidth:true,value:keep.line||String(first.line),options:lines.map(item=>({value:String(item.line),label:lineName(item)}))}]:[]),
    {name:'productMode',label:'What to do with the product',type:'select',fullWidth:true,value:keep.productMode||'keep',options:openRequest||owedBack||!lines.length?productModes.slice(0,1):productModes},
    {name:'q',label:'Only when changing: find the new product (name or model)',maxLength:100,fullWidth:true,placeholder:'For example F-91W',value:keep.q||''},
    noteField(['DELIVERY ADDRESS']),
    {name:'addressChange',label:'Delivery address',type:'select',fullWidth:true,value:keep.addressChange||'keep',options:[{value:'keep',label:'Keep the address'},{value:'change',label:'Change the address using the fields below'}]},
    ...addressDialogFields({...order.address,...(keep.name!==undefined?{name:keep.name,phone:keep.phone,alternatePhone:keep.alternatePhone,street:keep.street,city:keep.city,state:keep.state,pincode:keep.pincode}:{})}).map(field=>({...field,required:false})),
    ...(openRequest?[{name:'withdraw',label:'Customer cancellation request',type:'select',value:keep.withdraw||'keep',options:[{value:'keep',label:'Keep it open'},{value:'withdraw',label:'It was only about the address: mark it withdrawn'}],help:'Withdrawing it lets the order continue. No refund is made either way.'}]:[]),
    {name:'reason',label:'Reason for the change (private, kept in the history)',required:true,minLength:3,maxLength:500,fullWidth:true,value:keep.reason||'',
     help:order.trackingId?'A courier tracking ID is already saved: check the courier label too. The customer sees what changed, not this reason.':'The customer sees what changed, not this reason.'},
  ];
  return formDialog(`Edit order ${order.id}`,fields,'Review changes');
}
// What the server must be asked for; throws a plain message (the form then opens again with the same entries).
function editRequestFrom(order,values){
  const lines=editableLines(order);
  const item=lines.find(entry=>String(entry.line)===String(values.line||lines[0]?.line));
  const request={reason:String(values.reason||'').trim()};
  if(values.productMode==='reprice'||values.productMode==='change'){
    if(!item)throw new Error('This order has no product that can be changed here.');
    request.product={mode:values.productMode,line:item.line,currentVariantId:item.variantId};
  }
  if(values.addressChange==='change')request.address=addressFromDialog(values);
  if(values.withdraw==='withdraw')request.withdrawCancellationRequest=true;
  if(!request.product&&!request.address&&!request.withdrawCancellationRequest)throw new Error('Nothing is chosen yet: change the product, update its price, or change the address.');
  if(values.productMode==='change'&&String(values.q||'').trim().length<2)throw new Error('Type the new product name or model to search for.');
  return {request,item};
}
async function chooseNewProduct(order,item,query){
  const outside=order.deliveryMethod==='outstation'||Boolean(order.deliveryRequestId);
  const found=((await api('/api/admin/inventory?q='+encodeURIComponent(query))).inventory||[]).filter(row=>row.variantId!==item.variantId);
  const usable=found.filter(row=>row.stock>=item.quantity&&row.gstHidden!==true&&(!outside||row.outsideDelivery===true));
  if(!usable.length)throw new Error(found.length?`Found ${found.length} match(es), but none has enough stock${outside?' and is marked for delivery outside Neemuch':''}.`:'No other product matches that search.');
  const picked=await formDialog(`Choose the new product for ${order.id}`,[
    noteField([`Replacing: ${lineName(item)}`,'The new product is priced at its current customer price; you see the new total next.']),
    {name:'product',label:'New product',type:'select',required:true,fullWidth:true,value:'',options:[{value:'',label:'Choose the product...'},...usable.map(row=>({value:`${row.productId}|${row.variantId}`,label:[row.productName,row.colour,row.size,row.storeName,`${row.stock} in stock`].filter(Boolean).join(' · ')}))]},
  ],'Show new total');
  if(!picked)return null;
  const [productId,variantId]=String(picked.product||'').split('|');
  if(!productId||!variantId)throw new Error('Choose the new product.');
  return {productId,variantId};
}
async function editOrderForm(orderId){
  const order=await orderForChange(orderId);
  let previous=null;
  for(;;){
    const values=await askEdit(order,previous);
    if(!values)return false;
    let step;
    try{
      step=editRequestFrom(order,values);
      if(values.productMode==='change'){
        const chosen=await chooseNewProduct(order,step.item,String(values.q).trim());
        if(!chosen)return false;
        Object.assign(step.request.product,chosen);
      }
    }catch(cause){status(cause.message);previous=values;continue;}
    const {request}=step;
    let preview;
    try{preview=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/edit-preview`,{method:'POST',body:JSON.stringify({...request,reason:undefined})});}
    catch(cause){status(cause.message);previous=values;continue;}
    const money=preview.money,owed=money.pendingPaise,back=money.toReturnPaise;
    const lines=[`Order ${order.id}`];
    if(preview.to){
      lines.push(preview.mode==='reprice'?`Price updated: ${preview.to.productName} · Rs ${rupeesText(preview.from.unitPrice)} to Rs ${rupeesText(preview.to.unitPrice)} each`
        :`Product: ${preview.from.productName} to ${preview.to.productName}`,
        `New price: Rs ${rupeesText(preview.to.unitPrice)} × ${preview.to.quantity} = Rs ${rupeesText(preview.to.lineTotal)}`,
        preview.stockMoves?'Stock moves from the old product to the new one.':'No stock moves.');
      lines.push(`Kept as they are: discount Rs ${rupeesText(money.discount)} · delivery charge Rs ${rupeesText(money.deliveryFee)}${Number(money.tryAtHomeFee)?` · other fees Rs ${rupeesText(money.tryAtHomeFee)}`:''}`);
      lines.push(`Old total: Rs ${paiseText(money.oldTotalPaise)}`,`New total: Rs ${paiseText(money.newTotalPaise)}`,
        `Already paid: Rs ${paiseText(money.paidPaise)}`,`Difference: ${money.differencePaise>=0?'+':'-'}Rs ${paiseText(Math.abs(money.differencePaise))}`);
      if(money.kind==='cod')lines.push(`Amount to collect on delivery: Rs ${rupeesText(money.oldCodDue)} to Rs ${rupeesText(money.newCodDue)} (after the Rs ${rupeesText(money.codAdvance)} already paid)`);
      else if(owed>0)lines.push(`Rs ${paiseText(owed)} will be pending.`);
      else if(back>0)lines.push(`Rs ${paiseText(back)} will be owed back to the customer. Nothing is sent automatically: you record the return afterwards.`);
      else lines.push('The paid amount covers the new total.');
      lines.push('GST is worked out again on the new total from the order date.');
    }
    if(preview.addressChanged)lines.push('The delivery address is updated too.');
    if(preview.withdraw)lines.push('The cancellation request is closed.');
    const fields=[noteField(lines)];
    if(owed>0)fields.push({name:'paid',label:`Has the customer paid the pending Rs ${paiseText(owed)}?`,type:'select',required:true,fullWidth:true,value:'',options:[
      {value:'',label:'Choose...'},{value:'later',label:`Not yet: save the order with Rs ${paiseText(owed)} pending`},{value:'now',label:'Yes, the customer paid: record the payment next'}]});
    const confirmed=await formDialog(`Review changes to ${order.id}`,fields,'Save changes');
    if(!confirmed)return false;
    const body={...request,reason:request.reason};
    if(request.product)body.expectedTotalPaise=money.newTotalPaise;
    if(owed>0&&confirmed.paid==='now'){
      const payment=await formDialog(`Record the pending Rs ${paiseText(owed)} for ${order.id}`,[
        noteField(['It is saved as a separate payment. The first payment record is not changed.']),
        ...paymentDialogFields(owed/100,'paymentDate','Actual payment date','I checked that the money really arrived (bank credit or cash in hand)'),
      ],'Save order and record payment');
      if(!payment)return false;
      const receipt=receiptFromDialog(payment,owed/100);
      body.balancePayment={method:receipt.method,amount:receipt.amount,paymentDate:payment.paymentDate,reference:receipt.reference,bankCreditVerified:true};
    }
    const result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/edit`,{method:'PATCH',body:JSON.stringify(body)});
    const after=result.pendingPaise>0?` Rs ${paiseText(result.pendingPaise)} is pending.`:result.toReturnPaise>0?` Rs ${paiseText(result.toReturnPaise)} is to be returned to the customer.`:'';
    status(`${order.id} saved.${result.productName?` Product: ${result.productName}.`:''}${result.deliveryRequestUpdated?' The outside delivery request was updated too.':''}${after}${result.auditRecorded===false?' Warning: the audit log entry could not be saved.':''}`);
    return true;
  }
}
async function cancelAndReplaceOrder(orderId){
  const order=await orderForChange(orderId);
  if(order.paymentMethod!=='cashfree'||order.paymentStatus!=='paid')throw new Error('Only a paid Cashfree order can be replaced this way.');
  const openRequest=order.cancellationRequest?.status==='requested';
  const localOrder=order.deliveryMethod!=='outstation'&&!order.deliveryRequestId;
  const extra=[];
  if(openRequest)extra.push({name:'cancellation',label:'This customer asked to cancel the order',type:'select',required:true,fullWidth:true,value:'',options:[
    {value:'',label:'Choose before replacing...'},{value:'close',label:'It was only about the address: close the request and replace'}],
    help:'If they want their money back, press Cancel here and use Refund via Cashfree.'});
  if(localOrder)extra.push({name:'area',label:'Delivery area of the new address',type:'select',fullWidth:true,value:'local',options:[
    {value:'local',label:'Local delivery (stop if the PIN is not a local one)'},{value:'courier',label:'Courier: the new address is outside the local area'}],
    help:'Courier is possible only for a single product line that allows delivery outside Neemuch. Totals and delivery charge stay the same.'});
  const values=await formDialog(`No refund will be issued: replace ${order.id}`,[
    noteField(moneySummaryLines(order,'replace')),
    ...extra,
    ...addressDialogFields(order.address),
    {name:'reason',label:'Reason (the customer will see this)',required:true,minLength:3,maxLength:500,fullWidth:true},
    {name:'confirmation',label:`No refund will be issued. Type ${order.id} to confirm`,required:true,maxLength:40,fullWidth:true,
     help:`This cancels ${order.id} and creates a new paid order with the same items for the address above. The Rs ${order.grandTotal} already paid moves to the new order. Totals and delivery charge stay the same.`},
  ],'Cancel (no refund) & replace');
  if(!values)return false;
  if(String(values.confirmation||'').trim()!==order.id)throw new Error('The order ID did not match. Nothing was changed.');
  const result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/cancel-and-replace`,{method:'POST',body:JSON.stringify({address:addressFromDialog(values),reason:String(values.reason||'').trim(),confirmation:order.id,closeCancellationRequest:values.cancellation==='close',courierOutsideLocalArea:values.area==='courier'})});
  status(`${order.id} replaced by ${result.orderId}. No refund was issued.${result.auditRecorded===false?' Warning: the audit log entry could not be saved.':''}`);
  return true;
}
async function confirmExistingOrderPayment(order){
  const amount=Number(order.grandTotal);
  const dateParts=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(part=>[part.type,part.value]));
  const values=await formDialog(`Verify payment for ${order.id}`,[
    {name:'method',label:'Payment method',type:'select',required:true,options:[{value:'upi',label:'UPI / direct QR'},{value:'bank_transfer',label:'Bank transfer'},{value:'cash',label:'Cash'}]},
    {name:'amount',label:'Exact amount received (Rs)',type:'number',required:true,min:amount,max:amount,step:1,value:amount},
    {name:'paymentDate',label:'Actual payment date',type:'date',required:true,value:`${dateParts.year}-${dateParts.month}-${dateParts.day}`},
    {name:'reference',label:'UTR / bank transaction ID / unique cash receipt ID',required:true,minLength:6,maxLength:50},
    {name:'verification',label:'I checked the actual bank credit or cash received',type:'select',required:true,options:[{value:'',label:'Choose verification'},{value:'verified',label:'Yes, credit or cash is verified'}],help:'A customer screenshot or UTR alone is not proof of payment.'},
  ],'Verify & Confirm Paid Order');
  if(!values)return false;
  if(values.verification!=='verified'||Number(values.amount)!==amount)throw new Error('Verify the exact received amount before confirming.');
  const result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/external-payment`,{method:'PATCH',body:JSON.stringify({method:values.method,amount,paymentDate:values.paymentDate,reference:String(values.reference||'').trim(),bankCreditVerified:true})});
  status(`${result.idempotent?'Already recorded':'External payment recorded'} on order ${result.order.id}. ${result.order.status==='payment_review_required'?'Stock needs manual review.':''}`);
  return true;
}
const BULK_PRODUCT_FEATURE_ACTIONS={
  'outside-delivery-enable':{feature:'outsideNeemuchDeliveryEnabled',enabled:true,label:'Enable Outside Delivery'},
  'outside-delivery-disable':{feature:'outsideNeemuchDeliveryEnabled',enabled:false,label:'Disable Outside Delivery'},
  'exchange-enable':{feature:'exchangeAvailable',enabled:true,label:'Enable Exchange'},
  'exchange-disable':{feature:'exchangeAvailable',enabled:false,label:'Disable Exchange'},
  'try-at-home-enable':{feature:'tryAtHomeEnabled',enabled:true,label:'Enable Try at Home'},
  'try-at-home-disable':{feature:'tryAtHomeEnabled',enabled:false,label:'Disable Try at Home'},
};
function bulkToolbar(resource,statuses){return `<div class="actions bulk-toolbar"><label class="bulk-select bulk-select-all"><input type="checkbox" id="bulk-select-all-${resource}" data-bulk-select-all="${resource}"> ${resource==='products'||resource==='orders'?'Select all on this page':'Select all'}</label><span><strong id="bulk-count-${resource}">0</strong> selected</span><select data-bulk-target="${resource}"><option value="">Bulk action...</option>${statuses.map(value=>`<option value="${value}">${escapeText(resource==='products'&&value==='UNPUBLISH'?'Unpublish selected':resource==='products'&&value==='REMOVE'?'Remove selected (archive)':value==='SET_COMMISSION'?'Set commission':value==='SET_GST'?'Set GST / HSN':value.replaceAll('_',' '))}</option>`).join('')}${resource==='products'?Object.entries(BULK_PRODUCT_FEATURE_ACTIONS).map(([value,setting])=>`<option value="${value}">${escapeText(setting.label)}</option>`).join(''):''}</select><button data-action="bulk-transition" data-resource="${resource}">Apply once</button>${resource==='orders'?'<button type="button" class="secondary" data-action="print-labels">Print labels</button>':''}</div>`;}
function syncBulkSelectionUi(resource){const boxes=[...byId('content').querySelectorAll(`[data-bulk-select="${resource}"]`)];const selected=boxes.filter(box=>box.checked).length;const count=byId(`bulk-count-${resource}`);if(count)count.textContent=String(resource==='orders'&&orderAllMatching?orderAllMatching.length:selected);if(resource==='orders'){syncOrderSelectBanner(boxes.length,selected);const print=byId('content').querySelector('[data-action="print-labels"]');if(print)print.hidden=!selected&&!orderAllMatching;}const selectAll=byId(`bulk-select-all-${resource}`);if(selectAll){selectAll.checked=boxes.length>0&&selected===boxes.length;selectAll.indeterminate=selected>0&&selected<boxes.length;selectAll.disabled=boxes.length===0;}}
function addBulkControls(resource,statuses,selector){for(const key of [...bulkSelection])if(key.startsWith(`${resource}:`))bulkSelection.delete(key);const root=byId('content');root.querySelector('h2')?.insertAdjacentHTML('afterend',bulkToolbar(resource,statuses));const seen=new Set();root.querySelectorAll(selector).forEach(container=>{const id=resource==='orders'?container.querySelector('h3')?.textContent:container.querySelector('[data-id]')?.dataset.id;if(!id||seen.has(id))return;seen.add(id);container.insertAdjacentHTML('afterbegin',`<label class="bulk-select"><input type="checkbox" data-bulk-select="${resource}" value="${escapeText(id)}"> Select</label>`);});syncBulkSelectionUi(resource);}
async function bulkSetProductCommission(ids){
  const items=ids.map(id=>currentShopProducts.find(product=>product.id===id));
  if(items.some(item=>!item))throw new Error('Selected products changed. Refresh and select them again.');
  const values=await formDialog(`Set commission for ${items.length} selected product(s)`,[
    {name:'mode',label:'Commission mode',type:'select',required:true,value:'custom',
      options:[{value:'custom',label:'Custom rate for selected products'},{value:'default',label:'Reset selected products to default (5%)'}],
      help:`Applies only to these ${items.length} selected products. Every customer price must remain within its recorded MRP.`},
    {name:'rate',label:'Custom commission (%)',type:'number',required:true,value:'5.00',min:0,max:100,step:'0.01',
      help:'Enter 0 to 100, with up to two decimal places. Ignored when resetting to default.'},
  ],'Apply commission to selection');
  if(!values)return;
  if(!['custom','default'].includes(values.mode))throw new Error('Choose a valid commission mode.');
  const entered=String(values.rate).trim();
  if(values.mode==='custom'&&!/^(?:100(?:\.0{1,2})?|\d{1,2}(?:\.\d{1,2})?)$/.test(entered))
    throw new Error('Enter a rate between 0% and 100% with at most two decimal places.');
  const override=values.mode==='default'?null:Math.round(Number(entered)*100);
  const basis=override??500;
  const overMrp=items.filter(item=>(
    item.pricePaise+Math.floor((item.pricePaise*basis+5000)/10000)>item.originalPricePaise
  ));
  if(overMrp.length)throw new Error(`This commission would exceed the recorded MRP for ${overMrp.length} selected product(s), including ${overMrp.slice(0,2).map(item=>item.name).join(', ')}. Nothing was changed. Lower the rate.`);
  const result=await api('/api/admin/shop-products/bulk-commission',{
    method:'PATCH',body:JSON.stringify({ids,commissionBasisPoints:override}),
  });
  for(const id of ids)bulkSelection.delete(`products:${id}`);
  status(`Bulk commission saved: ${result.updatedCount} of ${result.selectedCount} selected product(s) changed to ${(basis/100).toFixed(2)}% (${override===null?'default':'custom'}).${result.unchangedCount?' '+result.unchangedCount+' already matched.':''}`);
}
// Confirm the list first, skip what cannot move, and say afterwards what did not change.
async function bulkOrderTransition(ids,target){
  const records=new Map((orderAllMatching||currentOrders).map(order=>[order.id,order]));
  const {eligible,skipped}=planBulkOrders(ids,records,target);
  const label=target.replaceAll('_',' ');
  const many=count=>`${count} order${count===1?'':'s'}`;
  const skippedLines=skipped.length?[`Skipped, will not change (${skipped.length}):`,...skipped.map(item=>`${item.id} — ${item.reason}`)]:[];
  if(!eligible.length){
    await formDialog(`No selected order can be marked ${label}`,[noteField(skippedLines)],'Close');
    return false;
  }
  const lines=[...eligible,...skippedLines];
  let reason=null;
  if(target==='cancelled'){
    reason=await cancellationReasonFor(['Nothing is refunded by this action.',...keptBookingLines(eligible,records),...lines],`Cancel ${many(eligible.length)}?`,`Cancel ${many(eligible.length)}`);
    if(!reason)return false;
  }else if(!await formDialog(`Mark ${many(eligible.length)} as ${label}?`,[noteField(lines)],'Confirm'))return false;
  let succeeded=0;const failures=[];
  for(const id of eligible){
    try{await api(`/api/admin/orders/${encodeURIComponent(id)}/status`,{method:'PATCH',body:JSON.stringify({status:target,...(reason?{reason}:{})})});succeeded+=1;bulkSelection.delete(`orders:${id}`);}
    catch(cause){failures.push(`${id} — ${cause.message}`);}
  }
  status(`${succeeded} of ${ids.length} selected order(s) marked ${label}.`);
  // A dialog, because reloading the list clears the page's message line.
  if(failures.length||skipped.length)await formDialog(`${succeeded} of ${many(ids.length)} updated`,[noteField([...(failures.length?[`Failed (${failures.length}):`,...failures]:[]),...skippedLines])],'Close');
  return true;
}
async function bulkTransition(resource){
  const ids=[...bulkSelection].filter(value=>value.startsWith(`${resource}:`)).map(value=>value.slice(resource.length+1));
  const target=document.querySelector(`[data-bulk-target="${resource}"]`)?.value;
  if(!ids.length)throw new Error('Select one or more records first.');if(!target)throw new Error('Choose a bulk action.');
     if(resource==='products'&&(target==='UNPUBLISH'||target==='REMOVE')){
    if(ids.length>100)throw new Error('Select at most 100 products per operation.');
    const products=ids.map(id=>currentShopProducts.find(item=>item.id===id));
    if(products.some(item=>!item))throw new Error('Selected products changed. Refresh and select again.');
    if(target==='UNPUBLISH'&&products.some(item=>item.status!=='PUBLISHED'))
      throw new Error('Select published products only for bulk unpublish.');
    const expected=target+' '+ids.length;
    const values=await formDialog((target==='REMOVE'?'Archive ':'Unpublish ')+ids.length+' products',[
      {name:'confirmation',label:(target==='REMOVE'?'Remove products from the admin and customer catalogue while preserving their records. ':'Hide products from customers while keeping them editable. ')+'Type '+expected,required:true}
    ],target==='REMOVE'?'Archive products':'Unpublish products');
    if(!values)return false;
    if(values.confirmation!==expected)throw new Error('Confirmation did not match. Nothing changed.');
    const result=await api('/api/admin/shop-products/manage',{
      method:'PATCH',body:JSON.stringify({ids,action:target})
    });
    ids.forEach(id=>bulkSelection.delete('products:'+id));
    status(result.count+' product(s) '+(target==='REMOVE'?'archived and removed from view.':'unpublished.'));
    return true;
  }
  if(resource==='products'&&target==='SET_GST'){
    if(ids.length>100)throw new Error('Select at most 100 products per GST update.');
    await setGstForProducts(ids);
    return;
  }
  if(resource==='products'&&target==='SET_COMMISSION'){
     await bulkSetProductCommission(ids);
     return;
   }
  if(resource==='products'&&Object.prototype.hasOwnProperty.call(BULK_PRODUCT_FEATURE_ACTIONS,target)){
    if(ids.length>100)throw new Error('Select no more than 100 products at a time.');
    const setting=BULK_PRODUCT_FEATURE_ACTIONS[target];
    const confirmation=await formDialog(`${setting.label} for ${ids.length} selected product(s)`,[
      {name:'confirmation',label:`Confirm ${setting.label.toLowerCase()} for all ${ids.length} selected product(s)`,type:'select',required:true,value:'',options:[
        {value:'',label:'Choose confirmation'},{value:'confirm',label:'Yes, apply this setting to the selected products'}
      ],help:'Other product settings, commission, MRP and inventory will not change. Exchange and Try at Home require at least two active sizes of the same colour.'}
    ],'Apply to selected products');
    if(!confirmation||confirmation.confirmation!=='confirm')return false;
    const result=await api('/api/admin/shop-products/bulk-features',{method:'PATCH',body:JSON.stringify({ids,feature:setting.feature,enabled:setting.enabled})});
    ids.forEach(id=>bulkSelection.delete(`products:${id}`));
    status(`${setting.label}: ${result.changed} of ${result.updated} product(s) changed; ${result.unchanged} already had that setting.`);
    return;
  }
if(resource==='orders')return bulkOrderTransition(ids,target);
  let reason=null;if(target==='cancelled')reason=await cancellationReasonFor();else if(target==='REJECTED'||target==='SUSPENDED')reason=await reasonFor(`Enter the ${target.toLowerCase()} reason`);if((target==='cancelled'||target==='REJECTED'||target==='SUSPENDED')&&!reason)return;
  const route={orders:id=>`/api/admin/orders/${encodeURIComponent(id)}/status`,vendors:id=>`/api/admin/vendors/${encodeURIComponent(id)}`,products:id=>`/api/admin/shop-products/${encodeURIComponent(id)}`,requests:id=>`/api/admin/shop-product-requests/${encodeURIComponent(id)}`,customers:id=>`/api/admin/customers/${encodeURIComponent(id)}`,inventory:id=>`/api/admin/inventory/${encodeURIComponent(id)}`}[resource];
  if(!route)throw new Error('Unsupported bulk action.');let succeeded=0;const failures=[];
  if(resource==='requests'){
    const result=await api('/api/admin/shop-product-requests/bulk',{method:'PATCH',body:JSON.stringify({ids,status:target,...(reason?{reason}:{})})});
    const updated=Array.isArray(result.updated)?result.updated:[];
    const unchanged=Array.isArray(result.failures)?result.failures:[];
    updated.forEach(item=>bulkSelection.delete(`requests:${item.id}`));
    succeeded=updated.length;
    unchanged.forEach(item=>failures.push(`${item.productName||item.id}: ${item.error||'Not updated.'}`));
  }else{
    for(const id of ids){try{const payload=resource==='customers'?{active:target==='enable'}:resource==='inventory'?{delta:Number(target)}:{status:target,...(reason?{reason}:{})};await api(route(id),{method:'PATCH',body:JSON.stringify(payload)});succeeded+=1;bulkSelection.delete(`${resource}:${id}`);}catch(cause){failures.push(`${id}: ${cause.message}`);}}
  }
  status(`${succeeded} of ${ids.length} selected record(s) updated.`);if(failures.length)error(`Some records were unchanged: ${failures.slice(0,3).join(' | ')}`);
}
const DELIVERY_ZONE_ID_PATTERN=/^[a-z0-9][a-z0-9_-]{0,79}$/;
let deliveryZoneConfiguration=null;

function deliveryZoneFeature(configuration){
  return (configuration?.features||[]).find(feature=>feature?.properties?.active===true&&feature?.geometry?.type==='Polygon')||null;
}
function deliveryZoneBoundaryText(configuration){
  const ring=deliveryZoneFeature(configuration)?.geometry?.coordinates?.[0];
  if(!Array.isArray(ring))return '';
  const points=ring.length>1?ring.slice(0,-1):ring;
  return points.map(point=>Array.isArray(point)?`${point[1]}, ${point[0]}`:'').filter(Boolean).join('\n');
}
function parseDeliveryZoneBoundary(text){
  const lines=String(text||'').split(/\r?\n/).map(line=>line.trim()).filter(Boolean);
  if(!lines.length)throw new Error('Enter at least three boundary points.');
  const points=lines.map((line,index)=>{
    const match=/^([^,]+),([^,]+)$/.exec(line);
    if(!match)throw new Error(`Boundary line ${index+1} must be latitude, longitude.`);
    const latitude=Number(match[1].trim()),longitude=Number(match[2].trim());
    if(!Number.isFinite(latitude)||latitude < -90||latitude > 90)throw new Error(`Boundary line ${index+1} has an invalid latitude.`);
    if(!Number.isFinite(longitude)||longitude < -180||longitude > 180)throw new Error(`Boundary line ${index+1} has an invalid longitude.`);
    return [longitude,latitude];
  });
  const unique=new Set(points.map(([longitude,latitude])=>`${longitude},${latitude}`));
  if(unique.size!==points.length)throw new Error('Boundary points must be distinct; do not repeat the first point.');
  if(points.length<3)throw new Error('A delivery boundary needs at least three distinct points.');
  return [...points,[...points[0]]];
}
function deliveryZonePayload(mode){
  const id=String(byId('delivery-zone-id')?.value||'').trim();
  const name=String(byId('delivery-zone-name')?.value||'').trim();
  if(!DELIVERY_ZONE_ID_PATTERN.test(id))throw new Error('Zone ID must use lowercase letters, numbers, hyphens, or underscores.');
  if(name.length<2||name.length>100)throw new Error('Zone name must be between 2 and 100 characters.');
  return {type:'FeatureCollection',enforcementMode:mode,features:[{type:'Feature',properties:{id,name,active:true},geometry:{type:'Polygon',coordinates:[parseDeliveryZoneBoundary(byId('delivery-zone-boundary')?.value)]}}]};
}
async function saveDeliveryZoneDraft(){
  const result=await api('/api/admin/delivery-zone',{method:'PATCH',body:JSON.stringify(deliveryZonePayload('pincode'))});
  renderDeliveryZone(result.configuration);status('Boundary draft saved. Customer delivery remains pincode-only.');
}
async function activateDeliveryZone(){
  const feature=deliveryZoneFeature(deliveryZoneConfiguration);
  if(!feature)throw new Error('Save a valid boundary draft before activating polygon delivery.');
  const confirmation=await formDialog('Activate polygon delivery',[{name:'confirmation',label:'Type ACTIVATE to block customers outside this approved boundary',required:true,maxLength:8,help:'This changes checkout requirements immediately. Customers must confirm a location inside the polygon.'}],'Activate Polygon Delivery');
  if(!confirmation)return;
  if(confirmation.confirmation!=='ACTIVATE')throw new Error('Type ACTIVATE exactly to enable polygon delivery.');
  const result=await api('/api/admin/delivery-zone',{method:'PATCH',body:JSON.stringify({...deliveryZoneConfiguration,enforcementMode:'polygon'})});
  renderDeliveryZone(result.configuration);status('Polygon delivery is active. Customers outside the approved boundary are blocked.');
}
async function usePincodeOnly(){
  const confirmation=await formDialog('Use pincode-only delivery',[{name:'confirmation',label:'Type PINCODE to disable polygon enforcement',required:true,maxLength:7,help:'The saved boundary draft will be retained for future activation.'}],'Use Pincode Only');
  if(!confirmation)return;
  if(confirmation.confirmation!=='PINCODE')throw new Error('Type PINCODE exactly to switch delivery mode.');
  const result=await api('/api/admin/delivery-zone',{method:'PATCH',body:JSON.stringify({...deliveryZoneConfiguration,enforcementMode:'pincode'})});
  renderDeliveryZone(result.configuration);status('Pincode-only delivery is active. The boundary draft was retained.');
}
function renderDeliveryZone(configuration){
  deliveryZoneConfiguration=configuration&&typeof configuration==='object'?configuration:{type:'FeatureCollection',enforcementMode:'pincode',features:[]};
  const feature=deliveryZoneFeature(deliveryZoneConfiguration),properties=feature?.properties||{},ring=feature?.geometry?.coordinates?.[0];
  const mode=deliveryZoneConfiguration.enforcementMode==='polygon'?'polygon':'pincode';
  const points=Array.isArray(ring)?Math.max(0,ring.length-1):0;
  const warning=mode==='polygon'
    ? '<p class="delivery-zone-warning delivery-zone-warning-active"><strong>Polygon delivery is active.</strong> Customers must confirm a location inside this saved boundary.</p>'
    : '<p class="delivery-zone-warning"><strong>Pincode-only delivery is active.</strong> Saving a boundary draft does not change customer delivery until you explicitly activate it.</p>';
  byId('content').innerHTML=`<section class="panel delivery-zone-panel"><h2>Delivery Zones</h2>${warning}<div class="facts"><div class="fact"><small>Enforcement mode</small><strong>${mode==='polygon'?'Polygon':'Pincode only'}</strong></div><div class="fact"><small>Zone name</small><strong>${escapeText(properties.name||'No saved boundary')}</strong></div><div class="fact"><small>Zone ID</small><strong>${escapeText(properties.id||'—')}</strong></div><div class="fact"><small>Active state</small><strong>${feature?'Saved draft':'No boundary'}</strong></div><div class="fact"><small>Boundary points</small><strong>${points}</strong></div></div><div class="delivery-zone-editor"><label>Zone ID<input id="delivery-zone-id" maxlength="80" value="${escapeText(properties.id||'neemuch-delivery-zone')}"><small class="field-help">Lowercase identifier for this boundary. It is shown only to private administration.</small></label><label>Zone name<input id="delivery-zone-name" maxlength="100" value="${escapeText(properties.name||'Neemuch delivery zone')}"></label><label class="delivery-zone-boundary">Boundary coordinates<textarea id="delivery-zone-boundary" rows="9" placeholder="24.123456, 74.123456">${escapeText(deliveryZoneBoundaryText(deliveryZoneConfiguration))}</textarea><small class="field-help">One point per line in latitude, longitude order. At least three distinct points are required. The app closes the GeoJSON ring automatically when saving.</small></label></div><div class="actions"><button data-action="save-delivery-zone-draft">Save Boundary Draft</button><button class="success" data-action="activate-delivery-zone"${feature?'':' disabled'}>Activate Polygon Delivery</button><button class="secondary" data-action="use-pincode-only">Use Pincode Only</button></div></section>`;
}

async function downloadGstReviewCsv() {
  const response=await fetch('/api/admin/tax-classifications/review.csv',{
    credentials:'include',headers:{'Accept':'text/csv'}
  });
  if(!response.ok)throw new Error('Unable to download the private GST review sheet.');
  const url=URL.createObjectURL(await response.blob());
  const link=document.createElement('a');
  link.href=url;link.download='Vibe4You_GST_CA_Review.csv';
  document.body.appendChild(link);
  try{link.click();}finally{link.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);}
}
async function uploadVerifiedGstCsv() {
  const picker=document.createElement('input');
  picker.type='file';picker.accept='.csv,text/csv';
  picker.style.display='none';
  document.body.appendChild(picker);
  picker.addEventListener('change',async()=>{
    try {
      const file=picker.files?.[0];if(!file)return;
      if(file.size>1000000)throw new Error('GST approval CSV must be smaller than 1 MB.');
      const csvText=await file.text();
      const approval=await formDialog('Approve source-verified GST rates',[
        {name:'confirmation',label:'Type APPROVE after verifying the uploaded rows and official evidence',required:true}
      ],'Import verified GST rows');
      if(!approval)return;
      if(approval.confirmation!=='APPROVE')throw new Error('Type APPROVE to import verified GST classifications.');
      const result=await api('/api/admin/tax-classifications/bulk',{
        method:'POST',body:JSON.stringify({confirmation:'APPROVE VERIFIED GST RATES',csvText})
      });
      status('Approved '+result.approved+' verified GST product classifications. Checkout prices and invoice issuance are unchanged.');
      await loadTab('shop-products');
    }catch(cause){error(cause.message);}finally{picker.remove();}
  },{once:true});
  picker.click();
}

/* GST: set once in Shop Products, applied everywhere (checkout, receipts, invoices, month-end). */
const GST_RATE_CHOICES=[
  {value:'18',label:'18%'},{value:'5',label:'5%'},{value:'12',label:'12%'},{value:'28',label:'28%'},{value:'40',label:'40%'},
  {value:'0',label:'0% (nil-rated, exempt or zero-rated)'},{value:'other',label:'Other rate (enter below)'}
];
const GST_USUAL_RATES=new Set(['0','0.25','1','1.5','3','5','12','18','28','40']);
function gstReasonText(reason,order){
  const [code,detail]=String(reason||'').split(':');
  const product=detail&&order?.items?(order.items.find(item=>item.productId===detail)?.productName||detail):detail;
  const map={
    classification_missing:'No GST set for “'+product+'”. Set it in Shop Products.',
    service_treatment_unverified:'The '+(detail==='try_at_home'?'try-at-home':'delivery')+' charge cannot be taxed until every product in the order has GST set.',
    place_of_supply_unverified:'The delivery state could not be verified.',
    order_total_does_not_reconcile:'The order figures do not reconcile to the amount paid.',
    order_amounts_invalid:'The order amounts are not valid.',discount_cannot_be_allocated:'The discount could not be allocated.',
    order_items_missing:'The order has no items.',order_date_invalid:'The order date is not valid.',
    issued_invoice_integrity_error:'The issued invoice failed its integrity check.',
    issued_invoice_inconsistent:'The issued invoice does not match the order total.',
    invoice_ledger_unreadable:'The invoice ledger could not be read.',
    gst_exceeds_order_total:'The GST is larger than the order total.',gst_view_failed:'GST could not be calculated.',
    invalid_checkout_snapshot:'The tax snapshot saved at checkout is not valid.'
  };
  return map[code]||String(code);
}
function gstBadge(gst){
  if(!gst)return '';
  if(gst.status==='set'){
    const type=gst.supplyType&&gst.supplyType!=='taxable'?' ('+escapeText(String(gst.supplyType).replaceAll('_','-'))+')':'';
    return '<p class="gst-badge gst-set"><strong>GST '+escapeText(gst.gstRate)+'%</strong>'+type+' | HSN '+escapeText(gst.hsnCode||'not entered')+' <small>since '+escapeText(gst.effectiveFrom)+'</small></p>';
  }
  if(gst.status==='scheduled')return '<p class="gst-badge gst-scheduled"><strong>GST '+escapeText(gst.gstRate)+'% starts '+escapeText(gst.effectiveFrom)+'</strong> | not applied to orders yet</p>';
  return '<p class="gst-badge gst-missing"><strong>GST not set</strong> | orders for this product show “GST Verification Required” until you set it.</p>';
}
function orderGstMarkup(order){
  const gst=order.gst;
  if(!gst||gst.status==='not_applicable')return '';
  if(gst.status==='verified'){
    const has=value=>value!==null&&value!==undefined&&value!=='';
    const split=gst.taxType==='IGST'?(has(gst.igst)?'IGST Rs '+escapeText(gst.igst)+' | ':''):(has(gst.cgst)&&has(gst.sgst)?'CGST Rs '+escapeText(gst.cgst)+' + SGST Rs '+escapeText(gst.sgst)+' | ':'');
    return '<div class="order-cancellation gst-verified"><strong>GST included in total: Rs '+escapeText(gst.gst)+'</strong><span>'+split+escapeText(gst.label)+'</span></div>';
  }
  const reasons=(gst.reasons||[]).map(reason=>escapeText(gstReasonText(reason,order))).join(' ');
  return '<div class="order-cancellation gst-warning"><strong>GST Verification Required</strong><span>'+reasons+'</span>'+(gst.goodsGstVerified!=null?'<small>GST verified on the products: Rs '+escapeText(gst.goodsGstVerified)+'</small>':'')+'</div>';
}
async function setGstForProducts(ids){
  const single=ids.length===1;
  const current=single?currentShopProducts.find(product=>product.id===ids[0])?.gst:null;
  const knownRate=current?.status==='set'&&GST_RATE_CHOICES.some(choice=>choice.value===current.gstRate);
  const values=await formDialog(single?'Set GST / HSN':'Set GST / HSN for '+ids.length+' selected products',[
    {name:'rate',label:'GST rate',type:'select',required:true,value:knownRate?current.gstRate:(current?.status==='set'?'other':'18'),options:GST_RATE_CHOICES,
      help:'Prices already include GST. Saving changes a customer price only for a shop marked No GST with GST prices applied.'},
    {name:'otherRate',label:'Other GST rate (%) - only if "Other rate" is chosen',type:'number',min:0,max:100,step:'0.01',
      value:current?.status==='set'&&!knownRate?current.gstRate:''},
    {name:'hsnCode',label:'HSN code',value:current?.hsnCode||'',help:'2 to 8 digits.'},
    {name:'supplyType',label:'Supply type',type:'select',required:true,value:current?.supplyType||'taxable',options:[
      {value:'taxable',label:'Taxable'},{value:'nil_rated',label:'Nil-rated (0%)'},{value:'exempt',label:'Exempt (0%)'},{value:'zero_rated',label:'Zero-rated (0%)'}]},
    {name:'note',label:'Source or note (optional)',help:'For example a notification number or your CA’s advice. Your name and the time are recorded automatically.'},
    {name:'effectiveFrom',label:'Applies to orders from (optional)',type:'date',help:'Leave empty: GST set for a product for the first time also applies to its past orders. Changing an existing rate starts today, so earlier orders keep the rate they were sold at.'}
  ],single?'Save GST':'Save GST for '+ids.length+' products');
  if(!values)return false;
  const rate=String(values.rate==='other'?values.otherRate:values.rate).trim();
  if(!/^(?:100(?:\.0{1,2})?|\d{1,2}(?:\.\d{1,2})?)$/.test(rate))throw new Error('Enter a GST rate between 0 and 100 with at most two decimals.');
  const hsn=String(values.hsnCode||'').trim();
  if(hsn&&!/^[0-9]{2,8}$/.test(hsn))throw new Error('HSN must be 2 to 8 digits.');
  const normalised=String(Number(rate));
  if(Number(rate)===0&&values.supplyType==='taxable')throw new Error('For 0% choose Nil-rated, Exempt or Zero-rated as the supply type.');
  if(Number(rate)>0&&values.supplyType!=='taxable')throw new Error('Nil-rated, exempt and zero-rated supplies must use 0%.');
  if(!GST_USUAL_RATES.has(normalised)){
    const sure=await formDialog('Unusual GST rate',[{name:'ok',label:normalised+'% is not a standard GST slab. Is it correct?',type:'select',required:true,value:'',
      options:[{value:'',label:'Choose'},{value:'yes',label:'Yes, '+normalised+'% is correct'}]}],'Continue');
    if(!sure||sure.ok!=='yes')return false;
  }
  const result=await api('/api/admin/tax-classifications/set',{method:'POST',body:JSON.stringify({
    productIds:ids,gstRate:rate,hsnCode:hsn,supplyType:values.supplyType,
    effectiveFrom:String(values.effectiveFrom||'').trim()||undefined,note:String(values.note||'').trim()||undefined
  })});
  ids.forEach(id=>bulkSelection.delete('products:'+id));
  await loadTab('shop-products');
  const past=result.appliesToPastOrders||0,today=result.startsToday||0;
  status('GST saved for '+result.approved+' product'+(result.approved===1?'':'s')+': '+result.gstRate+'%'+(result.hsnCode?' (HSN '+result.hsnCode+')':'')+'. '
    +(past?past+' product'+(past===1?'':'s')+' now '+(past===1?'applies':'apply')+' to past orders too. ':'')
    +(today?today+' product'+(today===1?'':'s')+' changed rate: the new rate applies from '+(result.effectiveFrom==='mixed'?'the date shown per product':result.effectiveFrom)+'; earlier orders keep their old rate. ':'')
    +'It applies to checkout, receipts, tax invoices and Month-end Bills automatically. Customer prices are unchanged, except for shops marked No GST with GST prices applied.');
  return true;
}

async function downloadTaxInvoice(orderId) {
  const path='/api/admin/orders/'+encodeURIComponent(orderId)+'/tax-invoice';
  const response=await fetch(path,{method:'GET',credentials:'include',headers:{Accept:'application/pdf'}});
  if(!response.ok){
    const data=await response.json().catch(()=>({}));
    throw new Error(data.error||'GST tax invoice is not yet issued.');
  }
  if(!(response.headers.get('Content-Type')||'').toLowerCase().startsWith('application/pdf')){
    throw new Error('Invalid tax invoice download.');
  }
  const blobUrl=URL.createObjectURL(await response.blob());
  const safeId=String(orderId).replace(/[^A-Za-z0-9_-]+/g,'-').slice(0,80)||'order';
  const link=document.createElement('a');
  link.href=blobUrl;
  link.download='vibe4you-tax-invoice-'+safeId+'.pdf';
  document.body.appendChild(link);
  try {link.click();} finally {
    link.remove();
    window.setTimeout(()=>URL.revokeObjectURL(blobUrl),30000);
  }
}

async function downloadOrderReceipt(orderId) {
  const path='/api/admin/orders/'+encodeURIComponent(orderId)+'/receipt';
  const response=await fetch(path,{method:'GET',credentials:'include',headers:{Accept:'application/pdf'}});
  if(!response.ok){
    const payload=await response.json().catch(()=>({}));
    throw new Error(payload.error||'Invoice download failed.');
  }
  if(!(response.headers.get('Content-Type')||'').toLowerCase().startsWith('application/pdf')){
    throw new Error('The admin service did not return an invoice PDF.');
  }
  const blob=await response.blob();
  const blobUrl=URL.createObjectURL(blob);
  const safeId=String(orderId).replace(/[^A-Za-z0-9_-]+/g,'-').slice(0,80)||'order';
  const link=document.createElement('a');
  link.href=blobUrl;
  link.download='vibe4you-receipt-'+safeId+'.pdf';
  document.body.appendChild(link);
  try { link.click(); } finally {
    link.remove();
    window.setTimeout(()=>URL.revokeObjectURL(blobUrl),30000);
  }
}

byId('content').addEventListener('click', async event => {
  const button=event.target.closest('[data-action]'); if(!button)return;
  button.disabled=true; error(''); status('');
  try {
    const action=button.dataset.action;
    if(action==='customer-page'){customerPage=Math.max(1,Number(button.dataset.page)||1);await loadTab('customers');return;}
    if(action==='shop-products-page'){
      shopProductPagination.page=Math.max(1,Number(button.dataset.page)||1);
      await loadTab('shop-products');return;
    }
    if(action==='approve-official-watch-rates'){
      const response=await formDialog('Government GST schedule: conventional Casio watches',[
        {name:'confirmation',label:'Type APPLY VERIFIED WATCH RATES to confirm 18% for listed Casio F-91W/A158WA watches',required:true}
      ],'Approve documented watch rates');
      if(!response)return;
      if(response.confirmation!=='APPLY VERIFIED WATCH RATES')throw new Error('Confirmation text does not match.');
      const result=await api('/api/admin/tax-classifications/apply-verified-watches',{
        method:'POST',body:JSON.stringify({confirmation:response.confirmation})
      });
      status('Applied source-backed watch GST to '+result.approved+' products. Customer prices unchanged.');
      await loadTab('shop-products');
      return;
    }
    if(action==='download-gst-review'){await downloadGstReviewCsv();status('GST review CSV downloaded. Research suggestions use documented government rates.');return;}
    if(action==='upload-gst-review'){await uploadVerifiedGstCsv();return;}
    if(action==='download-order-receipt'){await downloadOrderReceipt(button.dataset.id);status('Payment receipt download started.');return;}
    if(action==='set-gst-classification'){await setGstForProducts([button.dataset.id]);return;}
    if(action==='issue-gst-invoice'){
      const issued=await api('/api/admin/orders/'+encodeURIComponent(button.dataset.id)+'/tax-invoice',{method:'POST',body:'{}'});
      status('Issued GST tax invoice '+issued.invoiceNumber+'. Prices remain GST-inclusive.');
      return;
    }
    if(action==='download-gst-invoice'){await downloadTaxInvoice(button.dataset.id);status('GST tax invoice download started.');return;}
    if(action==='clear-order-filters'){orderFilters={...DEFAULT_ORDER_FILTERS};orderPage=1;byId('search').value='';await reloadOrders();return;}
    if(action==='order-quick'){await orderBarAction(button);return;}
    if(action==='order-row'){setOrderExpanded(button.closest('.order-entry'),button.dataset.id,button.getAttribute('aria-expanded')!=='true');return;}
    if(action==='order-filters-toggle'||action==='external-report-toggle'){
      const panel=button.closest('.order-filters');
      const open=panel.classList.contains('folded');
      panel.classList.toggle('folded',!open);button.setAttribute('aria-expanded',String(open));
      if(action==='order-filters-toggle')orderFiltersOpen=open;else externalReportOpen=open;
      return;
    }
    if(action==='order-page'){orderPage=Number(button.dataset.page)||1;await reloadOrders();byId('content').scrollIntoView();return;}
    if(action==='order-select-matching'){await selectAllMatchingOrders();return;}
    if(action==='print-label'){await openLabelView([button.dataset.id],new Map(currentOrders.map(order=>[order.id,order])));return;}
    if(action==='print-labels'){
      const ids=[...bulkSelection].filter(value=>value.startsWith('orders:')).map(value=>value.slice(7));
      if(!ids.length)throw new Error('Select one or more orders first.');
      if(ids.length>LABEL_LIMIT)throw new Error(`Print labels for at most ${LABEL_LIMIT} orders at a time.`);
      await openLabelView(ids,await ordersForLabels(ids));return;
    }
    if(action==='order-clear-selection'){clearOrderSelection();return;}
    if(action==='show-order'){await showOrder(button.dataset.id);return;}
    if(action==='create-owner') await createOwnerAccount();
    if(action==='save-delivery-zone-draft') await saveDeliveryZoneDraft();
    if(action==='activate-delivery-zone') await activateDeliveryZone();
    if(action==='use-pincode-only') await usePincodeOnly();
    if(action==='reset-customer-password') await resetCustomerPassword(button.dataset.id);
    if(action==='create-store') await createLocalStore();
    if(action==='edit-store') await editStore(button);
    if(action==='shop-gst'){await editShopGst(button.dataset.id);return;}
    if(action==='preview-shop-gst'){await showShopGstPreview(button.dataset.id);return;}
    if(action==='cancel-shop-gst'){await loadTab('vendors');return;}
    if(action==='apply-shop-gst'){
      await api(`/api/admin/vendors/${encodeURIComponent(button.dataset.id)}/gst-apply`,{method:'PATCH',body:'{}'});
      status('Checkout GST is now on for this shop.');await loadTab('vendors');return;
    }
    if(action==='create-shop-product') await createStoreProduct();
    if(action==='bulk-shop-products') await bulkUploadStoreProducts();
    if(action==='download-product-template') downloadProductCsvTemplate();
    if(action==='download-colour-product-template') downloadColourProductCsvTemplate();
    if(action==='edit-shop-product') await editStoreProduct(button);
    if(action==='edit-product-commission') await editProductCommission(button);
    if(action==='edit-product-identifiers') await editProductIdentifiers(button);
    if(action==='edit-dealer'){if(!await editAuthorisedDealer(button))return;}
    if(action==='edit-trust-info'){if(!await editProductTrustInfo(button.dataset.id))return;}
    if(action==='trust-gaps-page'){trustGapFilter.page=Math.max(1,Number(button.dataset.page)||1);await loadTab('trust-gaps');return;}
    if(action==='customer-request-update'){if(!await updateCustomerRequest(button.dataset.id))return;}
    if(action==='toggle-outside-delivery') await toggleOutsideNeemuchDelivery(button);
    if(action==='add-story'){if(!await addProductStory())return;}
    if(action==='remove-story'){if(!await removeProductStory(button.dataset.id))return;}
    if(action==='add-offer'){if(!await publishOffer())return;}
    if(action==='stop-offer'){await api(`/api/admin/offers/${encodeURIComponent(button.dataset.id)}/stop`,{method:'POST',body:'{}'});status('The offer was stopped. Customers stop seeing it within a minute.');}
    if(action==='outside-delivery-quote'){const request=(window.__outsideDeliveryRequests||[]).find(item=>item.id===button.dataset.id);if(!request)throw new Error('Delivery request not found.');if(!await quoteOutsideDelivery(request))return;}
    if(action==='outside-delivery-reject'){const request=(window.__outsideDeliveryRequests||[]).find(item=>item.id===button.dataset.id);if(!request)throw new Error('Delivery request not found.');if(!await rejectOutsideDelivery(request))return;}
    if(action==='outside-delivery-external-payment'){const request=(window.__outsideDeliveryRequests||[]).find(item=>item.id===button.dataset.id);if(!request)throw new Error('Delivery request not found.');if(!await confirmOutsideDeliveryPayment(request))return;}
    if(action==='outside-delivery-linked-order'){orderFilters={...EVERY_ORDER_FILTERS};orderPage=1;byId('search').value=button.dataset.id;byId('tabs').querySelector('[data-tab="orders"]').click();return;}
    if(action==='outside-delivery-followup'){outsideFollowupOnly=!outsideFollowupOnly;outsideDeliveryPage=1;renderOutsideDeliveryRequests(window.__outsideDeliveryRequests||[]);return;}
    if(action==='outside-delivery-page'){outsideDeliveryPage=Number(button.dataset.page);renderOutsideDeliveryRequests(window.__outsideDeliveryRequests||[]);return;}
    if(action==='create-manual-order'){if(!await createManualOrder())return;}
    if(action==='link-manual-order'||action==='unlink-manual-order'){const order=currentOrders.find(item=>item.id===button.dataset.id);if(!order)throw new Error('Order not found.');if(!await linkManualOrderAccount(order,action==='unlink-manual-order'))return;}
    if(action==='manual-order-payment'){const order=currentOrders.find(item=>item.id===button.dataset.id);if(!order)throw new Error('Order not found.');if(!await confirmExistingOrderPayment(order))return;}
    if(action==='mark-cod-paid') { const collectionMethod=await codCollectionMethodFor(); if(!collectionMethod)return; await api(`/api/admin/orders/${encodeURIComponent(button.dataset.id)}/payment`,{method:'PATCH',body:JSON.stringify({collectionMethod})}); status('COD balance marked paid after collection. Order confirmation remains separate.'); }
    if(action==='mark-try-home-late-fee-paid') { const collectionMethod=await lateFeeCollectionMethodFor(); if(!collectionMethod)return; await api(`/api/admin/orders/${encodeURIComponent(button.dataset.id)}/try-at-home-late-fee`,{method:'PATCH',body:JSON.stringify({collectionMethod})}); status('Try at Home late fee marked paid after collection.'); }
    if(action==='mark-cancellation-fee-paid') { const collectionMethod=await feeCollectionMethodFor('Collect cancellation fee'); if(!collectionMethod)return; await api(`/api/admin/orders/${encodeURIComponent(button.dataset.id)}/cancellation-fee`,{method:'PATCH',body:JSON.stringify({collectionMethod})}); status('Cancellation fee marked paid after collection.'); }
    if(action==='mark-exchange-fee-paid') { const collectionMethod=await feeCollectionMethodFor('Collect exchange fee'); if(!collectionMethod)return; await api(`/api/admin/orders/${encodeURIComponent(button.dataset.orderId)}/exchanges/${encodeURIComponent(button.dataset.id)}/fee`,{method:'PATCH',body:JSON.stringify({collectionMethod})}); status('Exchange fee marked paid after collection.'); }
    if(action==='exchange-status') { await api(`/api/admin/orders/${encodeURIComponent(button.dataset.orderId)}/exchanges/${encodeURIComponent(button.dataset.id)}/status`,{method:'PATCH',body:JSON.stringify({status:button.dataset.value})}); status(`Exchange ${button.dataset.value}.`); }
    if(action==='bulk-transition'){const completed=await bulkTransition(button.dataset.resource);if(completed===false)return;}
    if(action==='cashfree-refund'||action==='cashfree-refund-check'||action==='cashfree-payment-check'){if(!await cashfreeRefundAction(action,button))return;}
    if(action==='external-refund-cancel'){const order=currentOrders.find(item=>item.id===button.dataset.id);if(!order)throw new Error('Order details are no longer available. Refresh and try again.');if(!await recordExternalRefund(order))return;}
    if(action==='edit-order'||action==='edit-order-address'){if(!await editOrderForm(button.dataset.id))return;}
    if(action==='record-balance-payment'){if(!await recordBalancePayment(button.dataset.id))return;}
    if(action==='record-customer-return'){if(!await recordCustomerReturn(button.dataset.id))return;}
    if(action==='cancel-replace-order'){if(!await cancelAndReplaceOrder(button.dataset.id))return;}
    if(action==='keep-order'){if(!await keepOrderAfterCancellationRequest(button.dataset.id,button.dataset.requested||''))return;}
    if(action==='refund-cancel') {
      const order=currentOrders.find(item=>item.id===button.dataset.id);if(!order)throw new Error('Order details are no longer available. Refresh and try again.');
      const reason=await refundCancellationReasonFor(order);if(!reason)return;
      const result=await api(`/api/admin/orders/${encodeURIComponent(order.id)}/refund-cancel`,{method:'PATCH',body:JSON.stringify({reason})});
      status(result.pending?'Full refund submitted to Razorpay. Fulfillment is on hold until the signed refund confirmation arrives.':'Payment is already refunded; cancellation reconciliation is ready.');
    }
    if(action==='save-tracking-id') {
      const order=currentOrders.find(item=>item.id===button.dataset.id);
      if(!order)throw new Error('Order details are no longer available. Refresh the page.');
      const values=await formDialog(order.trackingId?'Edit courier tracking ID':'Add courier tracking ID',[
        {name:'trackingId',label:'Tracking ID / AWB number',required:true,maxLength:80,
         value:String(order.trackingId||''),
         help:'Enter the DTDC tracking (AWB) number. Saving shows it to this customer on Track Order with a "Track on DTDC" link.'}
      ],'Save tracking ID');
      if(!values)return;
      const trackingId=String(values.trackingId||'').trim();
      if(!/^[A-Za-z0-9][A-Za-z0-9._/-]{3,79}$/.test(trackingId))
        throw new Error('Tracking ID must be 4-80 characters (letters, numbers, -, _, . or /).');
      await api('/api/admin/orders/'+encodeURIComponent(order.id)+'/tracking',{
        method:'PATCH',body:JSON.stringify({trackingId})
      });
      status('Tracking ID saved. The customer now sees it on Track Order with a Track on DTDC link.');
    }
    if(action==='order-status') { const nextStatus=button.dataset.value; let reason=null; if(nextStatus==='cancelled'){const order=currentOrders.find(item=>item.id===button.dataset.id);if(!order)throw new Error('Order details are no longer available. Refresh and try again.');reason=await cancellationReasonFor(moneySummaryLines(order,'cancel'));if(!reason)return;} let acknowledge=false;const owingOrder=currentOrders.find(item=>item.id===button.dataset.id);if(['out_for_delivery','delivered'].includes(nextStatus)&&pendingPaiseOf(owingOrder)>0){if(!await formDialog('Balance still pending',[noteField([`Rs ${paiseText(pendingPaiseOf(owingOrder))} is still pending on ${owingOrder.id}.`,'You can continue. The order keeps showing the pending amount until the payment is recorded.'])],'Continue anyway'))return;acknowledge=true;} await api(`/api/admin/orders/${encodeURIComponent(button.dataset.id)}/status`,{method:'PATCH',body:JSON.stringify({status:nextStatus,reason,...(acknowledge?{acknowledgePendingBalance:true}:{})})}); status(nextStatus==='cancelled'?'Order cancelled and the reason is visible to the customer.':'Order status updated.'); }
    if(action==='vendor') { const nextStatus=button.dataset.value; let reason=null; if(['REJECTED','SUSPENDED'].includes(nextStatus)){reason=await reasonFor(`Enter the ${nextStatus.toLowerCase()} reason`);if(!reason)return;} await api(`/api/admin/vendors/${encodeURIComponent(button.dataset.id)}`,{method:'PATCH',body:JSON.stringify({status:nextStatus,reason})}); status('Shop application status updated.'); }
    if(action==='remove-shop-product'){
      const values=await formDialog('Archive '+(button.dataset.name||'this product'),[
        {name:'confirmation',label:'Remove product from both catalogues and keep its history. Type REMOVE',required:true}
      ],'Archive product');
      if(!values)return;
      if(values.confirmation!=='REMOVE')throw new Error('Confirmation did not match. Product unchanged.');
      await api('/api/admin/shop-products/manage',{
        method:'PATCH',body:JSON.stringify({ids:[button.dataset.id],action:'REMOVE'})
      });
      status('Product archived and removed from the catalogue.');
    }
    if(action==='shop-product') { const nextStatus=button.dataset.value; let reason=null; if(nextStatus==='REJECTED'){reason=await reasonFor('Enter the product rejection reason');if(!reason)return;} await api(`/api/admin/shop-products/${encodeURIComponent(button.dataset.id)}`,{method:'PATCH',body:JSON.stringify({status:nextStatus,reason})}); status('Shop product status updated.'); }
    if(action==='shop-product-request') { const nextStatus=button.dataset.value; let reason=null; if(nextStatus==='REJECTED'){reason=await reasonFor('Enter the product-request rejection reason');if(!reason)return;} await api(`/api/admin/shop-product-requests/${encodeURIComponent(button.dataset.id)}`,{method:'PATCH',body:JSON.stringify({status:nextStatus,reason})}); status('Product request status updated.'); }
    if(action==='product-review') {
      const nextStatus=button.dataset.value;
      await api("/api/admin/product-reviews/"+encodeURIComponent(button.dataset.id),
        {method:'PATCH',body:JSON.stringify({status:nextStatus})});
      status("Product review "+nextStatus+".");
    }
    if(action==='store-review') { const nextStatus=button.dataset.value; await api(`/api/admin/store-reviews/${encodeURIComponent(button.dataset.id)}`,{method:'PATCH',body:JSON.stringify({status:nextStatus})}); status(`Store review ${nextStatus}.`); }
    if(action==='inventory') { const delta=await inventoryAdjustment(); if(delta===null)return; await api(`/api/admin/inventory/${encodeURIComponent(button.dataset.id)}`,{method:'PATCH',body:JSON.stringify({delta})}); status('Inventory adjustment saved.'); }
    if(action==='customer') await api(`/api/admin/customers/${encodeURIComponent(button.dataset.id)}`,{method:'PATCH',body:JSON.stringify({active:button.dataset.value==='true'})});
    await loadTab(activeTab);
  } catch(cause){error(cause.message);} finally{button.disabled=false;}
});

const CUSTOMER_REQUEST_STATUS = {requested:'New',sourcing:'Arranging',available:'Available',unavailable:'Not available',closed:'Closed',cancelled:'Cancelled by customer'};
function renderCustomerRequests(items){
  const all=Array.isArray(items)?items:[];window.__customerRequests=all;const f=adminFilters['customer-requests'];
  const filtered=all.filter(item=>matchesAdminSearch(item,['id','productName','details','name','phone','status'])&&(f.status==='all'||item.status===f.status));
  const visible=filtered.slice(0,100);
  const when=value=>{const date=new Date(value);return Number.isFinite(date.getTime())?date.toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}):'';};
  const safeLink=value=>/^https?:\/\//i.test(value||'')?`<p><a href="${escapeText(value)}" target="_blank" rel="noopener noreferrer nofollow">Open the customer's link</a><br><small class="muted">${escapeText(value)}</small></p>`:'';
  const lines=value=>escapeText(value).replace(/\n/g,'<br>'); // the admin page blocks inline styles
  const cards=visible.map(item=>`<article class="card"><h3>${escapeText(item.productName)}</h3><small>${escapeText(item.id)} · ${escapeText(when(item.createdAt))}</small><p><strong>${escapeText(CUSTOMER_REQUEST_STATUS[item.status]||item.status)}</strong></p><p>${escapeText(item.name)} · <a href="tel:+91${escapeText(item.phone)}">${escapeText(item.phone)}</a></p><p>Quantity: ${escapeText(item.quantity)}</p>${item.details?`<p>${lines(item.details)}</p>`:''}${safeLink(item.link)}${item.reply?`<p class="muted"><strong>Reply shown to customer:</strong> ${lines(item.reply)}</p>`:''}${item.status==='cancelled'?'':`<div class="actions"><button data-action="customer-request-update" data-id="${escapeText(item.id)}">Update status / reply</button></div>`}</article>`).join('');
  const controls=[adminSelect('Status','status',all.map(item=>item.status),f.status)];
  const waiting=all.filter(item=>item.status==='requested').length;
  byId('content').innerHTML=`<h2>Customer product requests</h2><p class="muted">Customers ask here for products that are not on the website. Nothing is charged or reserved. ${waiting} new.</p>${adminFilterBar('Customer request filters',controls,filtered.length,all.length)}${filtered.length>visible.length?`<p class="muted">Showing the newest ${visible.length}. Use search or the status filter to find older ones.</p>`:''}<div class="grid">${cards||'<p>No customer requests match the current search and filters.</p>'}</div>`;
}
async function updateCustomerRequest(id){
  const item=(window.__customerRequests||[]).find(row=>row.id===id);if(!item)throw new Error('Request not found. Reload the tab.');
  const values=await formDialog('Update customer request',[
    {name:'status',label:'Status',type:'select',required:true,value:item.status,options:['requested','sourcing','available','unavailable','closed'].map(value=>({value,label:CUSTOMER_REQUEST_STATUS[value]}))},
    {name:'reply',label:'Reply shown to the customer (optional)',type:'textarea',value:item.reply||'',maxLength:500,help:'The customer sees this on the website. No message is sent automatically: call or WhatsApp them if it is urgent.'},
  ],'Save');
  if(!values)return false;
  try{await api(`/api/admin/customer-product-requests/${encodeURIComponent(id)}`,{method:'PATCH',body:JSON.stringify({status:values.status,reply:String(values.reply||''),previousUpdatedAt:item.updatedAt})});}
  catch(cause){await loadTab(activeTab);throw cause;}
  status('Customer request updated.');return true;
}

async function loadTab(tab) {
  error(''); byId('content').innerHTML='<p>Loading…</p>';
  try {
    const query=encodeURIComponent(byId('search').value.trim());
    const orderTicket=tab==='orders'?++orderRequest:0;
    if(tab!=='orders')hideOrderPins();
    const searchLabels={orders:'orders, customers or products','outside-delivery':'requests, products, stores or destinations',vendors:'shops, owners or contact details','shop-products':'products, brands or shops','shop-product-requests':'products, shops or requests',inventory:'products, variants or sizes','product-reviews':'products, customers or review text','store-reviews':'stores, customers or review text',customers:'customers, email or mobile','customer-requests':'products, customers or mobile','payment-alerts':'alerts, orders or payment references',audit:'audit actions, targets or results'};
    if(searchLabels[tab])byId('search').placeholder=`Search ${searchLabels[tab]}`;
    byId('search-form').hidden=!['orders','outside-delivery','vendors','shop-products','shop-product-requests','inventory','product-reviews','store-reviews','customers','customer-requests','payment-alerts','audit'].includes(tab);
    if(tab==='orders'){const [orders,invoiceSetup,external]=await Promise.all([api(`/api/admin/orders?${orderQuery()}`),api('/api/admin/invoicing/status'),api(`/api/admin/external-payments?month=${encodeURIComponent(externalPaymentMonth)}`)]);gstInvoiceReady=invoiceSetup.enabled===true;currentExternalPaymentReport=external.report;if(orderTicket===orderRequest&&activeTab==='orders')showOrders(orders);
      // A newer search drew the list first: draw it again, now with the invoice and external payment details.
      else if(activeTab==='orders'&&byId('content').querySelector('[aria-label="Order filters"]'))renderOrdersView();
      return;}
    if(tab==='outside-delivery'){const outside=await api('/api/admin/outside-delivery-requests');deliveryTeam=Array.isArray(outside.team)?outside.team:null;renderOutsideDeliveryRequests(outside.requests);return;}
    if(tab==='customer-requests'){renderCustomerRequests((await api('/api/admin/customer-product-requests')).requests);return;}
    if(tab==='vendors'){renderVendors((await api('/api/admin/vendors')).applications);addBulkControls('vendors',['UNDER_REVIEW','APPROVED','REJECTED','ACTIVE','SUSPENDED'],'.card');return;}
    if(tab==='shop-products'){
      const params=new URLSearchParams({
        page:String(shopProductPagination.page),pageSize:String(shopProductPagination.pageSize),
        q:byId('search').value.trim(),shop:shopProductFilter,
        status:adminFilters['shop-products'].status,category:adminFilters['shop-products'].category,
      });
      const [productResult,vendorResult]=await Promise.all([
        api('/api/admin/shop-products?'+params.toString()),api('/api/admin/vendors')
      ]);
      shopProductPagination=productResult.pagination;
      currentShopProducts=productResult.products; shopProductStores=vendorResult.applications;
      renderShopProducts(currentShopProducts,shopProductStores);
      const gstCoverage=await api('/api/admin/tax-classifications/coverage');
      const info=document.createElement('p');info.className='muted';
      info.textContent='GST classification: '+gstCoverage.approved+' approved of '+gstCoverage.published+' published; '+gstCoverage.pending+' pending. Source research: '+(gstCoverage.sourceBackedWatchMatches||0)+' watch matches, '+(gstCoverage.priceSensitiveRateSuggestions||0)+' price-dependent proposals, '+(gstCoverage.needsFurtherClassification||0)+' require more details. Customer prices unchanged.';
      byId('content').insertBefore(info,byId('content').firstChild?.nextSibling||null);
      addBulkControls('products',['UNDER_REVIEW','APPROVED','REJECTED','PUBLISHED','UNPUBLISH','REMOVE','SET_COMMISSION','SET_GST'],'.card');return;
    }
    if(tab==='dealers'){renderDealers(await api('/api/admin/authorised-dealers'));return;}
    if(tab==='trust-gaps'){const gaps=trustGapFilter;renderTrustGaps(await api('/api/admin/trust-gaps?'+new URLSearchParams({gap:gaps.gap,category:gaps.category,q:gaps.q,page:String(gaps.page),pageSize:'50'})));return;}
    if(tab==='stories'){renderStories(await api('/api/admin/product-stories?limit='+STORY_PAGE_SIZE));return;}
    if(tab==='offers'){renderOffers(await api('/api/admin/offers'));return;}
    if(tab==='shop-product-requests'){renderShopProductRequests((await api('/api/admin/shop-product-requests')).requests);addBulkControls('requests',['UNDER_REVIEW','APPROVED','REJECTED'],'.card');return;}
    if(tab==='inventory'){const snapshot=await api(`/api/admin/inventory?low=0&q=${query}`);inventoryShops=Array.isArray(snapshot.shops)?snapshot.shops:[];renderInventory(snapshot.inventory,inventoryShops);addBulkControls('inventory',['1','5','-1','-5'],'tbody tr');return;}
    if(tab==='product-reviews'){renderProductReviews((await api('/api/admin/product-reviews')).reviews);return;}
    if(tab==='store-reviews'){renderStoreReviews((await api('/api/admin/store-reviews')).reviews);return;}
    if(tab==='budget'){await renderPartnerBudget();return;}
    if(tab==='month-end'){await renderMonthEnd();return;}
    if(tab==='billing-audit'){renderBillingAudit((await api(`/api/admin/billing-audit?month=${encodeURIComponent(billingMonth)}`)).report);return;}
    if(tab==='customers'){const result=await api(`/api/admin/customers?q=${query}&page=${customerPage}&page_size=${customerPageSize}&status=${encodeURIComponent(adminFilters.customers.status)}`);customerPage=result.pagination.page;renderCustomers(result.customers,result.pagination);addBulkControls('customers',['enable','disable'],'tbody tr');return;}
    if(tab==='payment-alerts') return renderPaymentAlerts((await api('/api/admin/payment-alerts')).alerts);
    if(tab==='delivery-zone') return renderDeliveryZone((await api('/api/admin/delivery-zone')).configuration);
    if(tab==='system') return renderSystem((await api('/api/admin/system')).system);
    if(tab==='audit') return renderAudit((await api('/api/admin/audit')).audit);
  } catch(cause) { byId('content').innerHTML=''; error(cause.message); if(cause.message.includes('authentication')) showLogin(); }
}

function orderActionLabel(value){return ({placed:'Confirm Stock',confirmed:'Confirm Order',preparing:'Mark Preparing',packed:'Mark Packed',out_for_delivery:'Out for Delivery',delivered:'Mark Delivered',cancelled:'Cancel Order'})[value]||value.replaceAll('_',' ');}
function isPaidOnlineOrder(order){return ['upi','card'].includes(String(order?.paymentMethod||'').toLowerCase())&&order?.paymentStatus==='paid';}
function isRefundableCodAdvance(order){return order?.paymentMethod==='cod'&&order?.codAdvancePaid===true&&!['packed','out_for_delivery'].includes(order?.status)&&order?.paymentStatus!=='refunded';}
function activeRefundRequest(order){return ['submitting','submitted','processing','uncertain'].includes(String(order?.refundRequest?.status||''));}
function orderActions(order){
  const transitions={payment_pending:['cancelled'],payment_review_required:['placed','cancelled'],placed:['confirmed','cancelled'],confirmed:['preparing','packed','cancelled'],preparing:['packed','out_for_delivery','cancelled'],packed:['out_for_delivery','cancelled'],out_for_delivery:['delivered','cancelled']};
  const actions=transitions[order.status]||[];
  if(order.externalPayment)return order.cancellationRequest?.status==='requested'||order.paymentStatus==='refunded'?[]:actions.filter(status=>status!=='cancelled');
  if(order.cancellationRequest?.status==='requested')return actions.filter(status=>status==='cancelled');
  if(['submitting','submitted','processing','uncertain','failed'].includes(String(order.refundRequest?.status||'')))return actions.filter(status=>status==='cancelled');
  if(order.status==='payment_pending'&&order.paymentStatus!=='refunded') return [];
  return order.paymentStatus==='refunded'
    ? actions.filter(status=>status==='cancelled')
    : actions;
}
// The one next step for an order, used by both Cards and List; null when there is nothing to push forward.
function primaryOrderAction(order){
  if(['delivered','cancelled'].includes(order.status)||order.isPaymentTestOrder===true||order.fulfillmentRequired===false)return null;
  if(order.cancellationRequest?.status==='requested'||['submitting','submitted','processing','uncertain','failed'].includes(String(order.refundRequest?.status||'')))return null;
  const unverified=order.paymentMethod==='cashfree'&&!['paid','refunded','transferred'].includes(order.paymentStatus);
  if(order.status==='payment_pending'){
    if(order.paymentStatus==='pending'&&['external_pending','upi','card'].includes(order.paymentMethod))return {action:'manual-order-payment'};
    return unverified?{action:'cashfree-payment-check'}:null;
  }
  if(order.status==='payment_review_required'&&unverified)return {action:'cashfree-payment-check'};
  if(order.needsTracking)return {action:'save-tracking-id'};
  const next=orderActions(order).find(status=>status!=='cancelled');
  return next?{action:'order-status',value:next}:null;
}
// Moves that step to the front of the card's buttons and makes it the only highlighted one.
function markPrimaryAction(card,order){
  const bar=card.querySelector(':scope > .actions');
  if(!bar)return;
  bar.querySelectorAll(':scope > [data-action="order-status"]:not([data-value="cancelled"])').forEach(button=>{button.className='secondary';});
  const wanted=primaryOrderAction(order);
  const button=wanted&&bar.querySelector(`:scope > [data-action="${wanted.action}"]${wanted.value?`[data-value="${wanted.value}"]`:''}`);
  if(!button)return;
  button.className='success';
  button.dataset.primary='';
  bar.prepend(button);
}
function orderActionButton(order,next){
  if(next==='cancelled'&&(isPaidOnlineOrder(order)||isRefundableCodAdvance(order))){
    const refund=order.refundRequest||{};
    const amount=Number(isRefundableCodAdvance(order)?order.codAdvanceAmount:order.grandTotal||0);
    const amountText=rupeesText(amount);
    if(refund.status==='uncertain')return '<button class="secondary" disabled>Refund needs Razorpay review</button>';
    if(['submitting','submitted','processing'].includes(refund.status))return '<button class="secondary" disabled>Refund pending</button>';
    const retry=refund.status==='failed';
    return `<button class="danger" data-action="refund-cancel" data-id="${escapeText(order.id)}">${retry?'Retry ':''}Refund ₹${escapeText(amountText)} &amp; Cancel</button>`;
  }
  return `<button class="${next==='cancelled'?'danger':'success'}" data-action="order-status" data-id="${escapeText(order.id)}" data-value="${next}">${escapeText(orderActionLabel(next))}</button>`;
}

function statusTone(value){return ({payment_pending:'amber',payment_review_required:'rose',placed:'sky',confirmed:'blue',preparing:'violet',packed:'indigo',out_for_delivery:'teal',delivered:'green',cancelled:'red',payment_test_completed:'slate',pending:'yellow',approved:'green',rejected:'red',hidden:'slate',paid:'lime',failed:'crimson',refunded:'purple',refund_pending:'orange',partially_refunded:'fuchsia',review_required:'pink'})[String(value||'').toLowerCase()]||'slate';}
function statusBadge(value){const text=String(value||'unknown');return `<span class="status-badge tone-${statusTone(text)}">${escapeText(text.replaceAll('_',' '))}</span>`;}
function filterOptions(values,selected){return ['all',...Array.from(new Set(values.filter(Boolean))).sort()].map(value=>`<option value="${escapeText(value)}"${value===selected?' selected':''}>${value==='all'?'All':escapeText(value.replaceAll('_',' '))}</option>`).join('');}
function adminSearch(){return byId('search').value.trim().toLowerCase();}
function matchesAdminSearch(item,fields){const q=adminSearch();return !q||fields.some(field=>String(item?.[field]??'').toLowerCase().includes(q));}
function adminFilterBar(label,controls,shown,total){return `<section class="order-filters" aria-label="${escapeText(label)}">${controls.join('')}<div class="order-filter-summary"><span><strong>${shown}</strong> of ${total}</span></div></section>`;}
function adminSelect(label,key,values,selected){return `<label>${escapeText(label)}<select data-admin-filter="${escapeText(key)}">${filterOptions(values,selected)}</select></label>`;}
function renderOrders(orders){currentOrders=Array.isArray(orders)?orders:[];renderOrdersView();}
function orderQuery(extra={}){
  const params=new URLSearchParams({q:byId('search').value.trim(),page:String(orderPage),pageSize:String(orderPageSize)});
  for(const [key,value] of Object.entries({...orderFilters,...extra}))if(value)params.set(key,value);
  return params.toString();
}
// How many orders wait to be confirmed, beside "Orders" in the menu. It comes with the list, so costs nothing extra.
function showOrdersBadge(count){
  const button=byId('tabs').querySelector('[data-tab="orders"]');
  let badge=button.querySelector('.nav-badge');
  if(!count){badge?.remove();return;}
  if(!badge){badge=document.createElement('span');badge.className='nav-badge';button.append(badge);}
  badge.textContent=String(count);badge.title=`${count} order(s) to confirm`;
}
function showOrders(data){
  orderMeta=data;
  showOrdersBadge(data.counts?.to_confirm);
  orderPage=data.pagination.page;
  renderOrders(data.orders);
}
// Fetch the list again for new filters or another page, keeping the page on screen meanwhile.
async function reloadOrders(){
  const ticket=++orderRequest;
  error('');
  const data=await api(`/api/admin/orders?${orderQuery()}`);
  if(ticket===orderRequest&&activeTab==='orders')showOrders(data);
}
// A shortcut replaces the other filters and the search, so what it lists is what it counted.
async function openOrderShortcut(change){
  orderFilters={...DEFAULT_ORDER_FILTERS,...change};
  orderPage=1;
  byId('search').value='';
  await reloadOrders();
}
function orderPagerMarkup(){
  const {page,totalPages}=orderMeta.pagination;
  if(totalPages<=1)return '';
  return `<nav class="order-pager" aria-label="Order pages"><button class="secondary" data-action="order-page" data-page="${page-1}"${page<=1?' disabled':''}>Previous</button><span>Page ${page} of ${totalPages}</span><button class="secondary" data-action="order-page" data-page="${page+1}"${page>=totalPages?' disabled':''}>Next</button></nav>`;
}
// Shipping labels, 50 x 75 mm (Niimbot B1). A preview covers the page; printing it prints only the labels.
const LABEL_LIMIT=100;
let labelPageRule=null,labelReturnFocus=null;
// Fill labels top to bottom; what does not fit starts a second label instead of being shrunk.
function buildLabels(sheet,data){
  const made=[];
  let body;
  const start=()=>{
    const label=document.createElement('section');label.className='ship-label';
    label.innerHTML=`<div class="label-body"><p class="label-brand">Vibe4You · ${escapeText(data.ref)}<span> · 9/9</span></p></div>`;
    sheet.append(label);made.push(label);body=label.firstElementChild;
  };
  const fits=()=>body.scrollHeight<=body.clientHeight;
  const add=block=>{body.append(block);if(fits())return true;block.remove();if(body.children.length>1){start();body.append(block);if(fits())return true;block.remove();}return false;};
  const line=(className,text)=>{const block=document.createElement('p');block.className=className;block.textContent=text;return block;};
  const addText=(className,text)=>{
    if(add(line(className,text)))return;
    // Longer than a whole label: carry on word by word.
    let block=line(className,'');body.append(block);
    for(const word of text.split(/(?<=[\s,])/)){
      const before=block.textContent;block.textContent=before+word;
      if(!fits()&&before){block.textContent=before;start();block=line(className,word);body.append(block);}
    }
  };
  start();
  addText('label-to',data.name);
  addText('label-phone',data.phone);
  addText('label-address',data.address);
  addText('label-pin',data.pincode);
  const foot=document.createElement('div');foot.className='label-foot';
  foot.innerHTML=`${qrSvg(data.ref)}<div><p class="label-small">${escapeText(data.codHeading)}</p><p class="label-cod">${escapeText(data.codText)}</p><p class="label-small">${escapeText(data.courier)}</p></div>`;
  add(foot);
  // The page number's room was reserved while filling, so writing it cannot push text off a label.
  made.forEach((label,index)=>{label.querySelector('.label-brand span').textContent=made.length>1?` · ${index+1}/${made.length}`:'';});
}
function closeLabelView(){
  const view=byId('label-view');
  if(!view)return;
  view.remove();
  document.body.classList.remove('labels-open');
  if(labelPageRule){labelPageRule.sheet.deleteRule(labelPageRule.index);labelPageRule=null;}
  labelReturnFocus?.focus?.();
}
async function openLabelView(ids,orders){
  const ready=[],skipped=[];
  for(const id of ids){const reason=labelSkipReason(orders.get(id));if(reason)skipped.push(`${id} — ${reason}`);else ready.push(orders.get(id));}
  if(!ready.length){await formDialog('No shipping label to print',[noteField(skipped)],'Close');return;}
  closeLabelView();
  const view=document.createElement('div');
  view.id='label-view';view.setAttribute('role','dialog');view.setAttribute('aria-modal','true');view.setAttribute('aria-label','Shipping labels');
  view.innerHTML=`<div class="label-tools"><strong></strong><button type="button" data-label-action="print">Print</button><button type="button" class="secondary" data-label-action="close">Close</button><p class="muted">In the print window choose your label printer: paper 50 × 75 mm, no margins, scale 100%.</p>${skipped.length?`<p class="error">No label for: ${escapeText(skipped.join('; '))}</p>`:''}</div><div class="label-sheet"></div>`;
  labelReturnFocus=document.activeElement;
  document.body.append(view);
  document.body.classList.add('labels-open');
  const sheet=view.querySelector('.label-sheet');
  for(const order of ready)buildLabels(sheet,shippingLabel(order));
  view.querySelector('.label-tools strong').textContent=`${sheet.children.length} label(s) for ${ready.length} order(s)`;
  // Only while labels are open, so every other page still prints on normal paper.
  const styles=[...document.styleSheets].find(item=>item.href&&item.href.includes('/admin.css'));
  if(styles)labelPageRule={sheet:styles,index:styles.insertRule('@page { size: 50mm 75mm; margin: 0 }',styles.cssRules.length)};
  view.addEventListener('click',event=>{
    const action=event.target.closest('[data-label-action]')?.dataset.labelAction;
    if(action==='print')window.print();
    if(action==='close')closeLabelView();
  });
  view.querySelector('[data-label-action="print"]').focus();
}
document.addEventListener('keydown',event=>{if(event.key==='Escape')closeLabelView();});
// Selected orders that are not on this page are fetched with the same filters.
async function ordersForLabels(ids){
  const found=new Map(currentOrders.map(order=>[order.id,order]));
  for(let page=1,pages=1;page<=pages&&ids.some(id=>!found.has(id));page++){
    const data=await api(`/api/admin/orders?${orderQuery({page:String(page),pageSize:'100'})}`);
    pages=data.pagination.totalPages;
    for(const order of data.orders)found.set(order.id,order);
  }
  return found;
}
async function selectAllMatchingOrders(){
  const asked=orderRequest,query=orderQuery();
  const data=await api(`/api/admin/orders?${query}&idsOnly=1`);
  // A filter, search, page or section change while this was loading: these are not the orders on screen.
  if(asked!==orderRequest||query!==orderQuery()||activeTab!=='orders')return;
  orderAllMatching=data.records;
  for(const record of orderAllMatching)bulkSelection.add(`orders:${record.id}`);
  byId('content').querySelectorAll('[data-bulk-select="orders"]').forEach(box=>{box.checked=true;});
  syncBulkSelectionUi('orders');
}
function endOrderMatchingSelection(){
  if(!orderAllMatching)return;
  orderAllMatching=null;
  const ticked=new Set([...byId('content').querySelectorAll('[data-bulk-select="orders"]')].filter(box=>box.checked).map(box=>`orders:${box.value}`));
  for(const key of [...bulkSelection])if(key.startsWith('orders:')&&!ticked.has(key))bulkSelection.delete(key);
}
function clearOrderSelection(){
  orderAllMatching=null;
  for(const key of [...bulkSelection])if(key.startsWith('orders:'))bulkSelection.delete(key);
  byId('content').querySelectorAll('[data-bulk-select="orders"]').forEach(box=>{box.checked=false;});
  syncBulkSelectionUi('orders');
}
// After the whole page is ticked, offer the rest of the matching orders.
function syncOrderSelectBanner(boxes,ticked){
  const banner=byId('order-select-banner');
  if(!banner)return;
  const total=orderMeta.pagination.total;
  if(orderAllMatching)banner.innerHTML=`<span>All ${orderAllMatching.length} matching orders are selected.</span> <button type="button" class="link-button" data-action="order-clear-selection">Clear selection</button>`;
  else if(boxes>0&&ticked===boxes&&total>boxes)banner.innerHTML=`<span>The ${boxes} orders on this page are selected.</span> <button type="button" class="link-button" data-action="order-select-matching">Select all ${total} matching orders</button>`;
  else banner.innerHTML='';
  banner.hidden=!banner.innerHTML;
}
// Scroll to an order named on another card, loading it through search when it is not on the page.
async function showOrder(id){
  const find=()=>[...byId('content').querySelectorAll('.order-card')].find(card=>card.querySelector('h3')?.textContent===id);
  if(!find()){orderFilters={...EVERY_ORDER_FILTERS};orderPage=1;byId('search').value=id;await loadTab('orders');}
  const card=find();
  if(!card)throw new Error(`Order ${id} was not found.`);
  const entry=card.closest('.order-entry');
  if(entry)setOrderExpanded(entry,id,true);
  (entry||card).scrollIntoView({behavior:'smooth',block:'start'});
  card.classList.add('order-highlight');
  setTimeout(()=>card.classList.remove('order-highlight'),2500);
}
function orderItemMarkup(item){
  const store=item.storeName||item.storeId||'Vibe4You';
  const product=item.productName||item.name||item.productId||'Product';
  const variant=[item.size?`Size ${item.size}`:'',item.colourName||item.colour?`Color ${item.colourName||item.colour}`:''].filter(Boolean).join(' · ');
  return `<div class="order-item"><div><small>Store</small><strong>${escapeText(store)}</strong></div><div><small>Product</small><strong>${escapeText(product)}</strong><span>${escapeText(variant||'Variant not recorded')}</span></div><div><small>Quantity</small><strong>${escapeText(item.quantity||0)}</strong></div><div><small>Line total</small><strong>₹${escapeText(item.lineTotal??'-')}</strong></div></div>`;
}
const KEEP_ORDER_REASONS={customer_withdrew:'Customer withdrew (cancelled by mistake)',rejected_by_admin:'Reject cancellation'};
function canKeepOrder(order){
  return order.cancellationRequest?.status==='requested'&&!['cancelled','delivered'].includes(order.status)&&!order.replacedBy&&!order.refundRequest&&!order.externalRefund
    &&!['refunded','refund_pending','partially_refunded'].includes(order.paymentStatus);
}
function collectedFeeReminder(order){
  const entry=[...(Array.isArray(order.changeHistory)?order.changeHistory:[])].reverse().find(change=>{
    const closed=change.closedCancellationRequest||change.withdrawnCancellationRequest;
    return closed&&Number(closed.feeDue||0)>0&&closed.feePaid===true;
  });
  if(!entry)return '';
  const closed=entry.closedCancellationRequest||entry.withdrawnCancellationRequest;
  const when=new Date(closed.feeCollectedAt||entry.at);
  const date=Number.isNaN(when.getTime())?'':' on '+when.toLocaleString('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'});
  return `<p class="cancellation-fee-collected"><strong>${escapeText(`Rs ${closed.feeDue} cancellation fee was already collected${date} on an earlier request. Do not take it from the customer again; if you refund, press Collect fee only to record it.`)}</strong></p>`;
}
function closedCancellationMarkup(order){
  const entry=[...(Array.isArray(order.changeHistory)?order.changeHistory:[])].reverse().find(change=>change.closedCancellationRequest||change.withdrawnCancellationRequest);
  if(!entry)return '';
  const closed=entry.closedCancellationRequest||entry.withdrawnCancellationRequest;
  const when=new Date(entry.at);
  const date=Number.isNaN(when.getTime())?String(entry.at||''):when.toLocaleString('en-IN',{timeZone:'Asia/Kolkata',dateStyle:'medium',timeStyle:'short'});
  const reason=KEEP_ORDER_REASONS[closed.resolutionReason]||entry.reason||'';
  const note=closed.resolutionNote?' · Note: '+closed.resolutionNote:'';
  const fee=Number(closed.feeDue||0)>0&&closed.feePaid===true?` · Rs ${closed.feeDue} cancellation fee was collected`:'';
  return `<p class="muted cancellation-closed">${escapeText(`Cancellation request ${closed.status==='rejected'?'rejected':'withdrawn'} by admin · ${date}${reason?' · '+reason:''}${note}${fee}`)}</p>`;
}
async function keepOrderAfterCancellationRequest(orderId,requestedAt){
  const values=await formDialog(`Keep order ${orderId}`,[
    {name:'reason',label:'Why is the order being kept?',type:'select',required:true,fullWidth:true,value:'',options:[
      {value:'',label:'Choose a reason...'},...Object.entries(KEEP_ORDER_REASONS).map(([value,label])=>({value,label}))],
     help:'The order stays active and the payment is not refunded.'},
    {name:'note',label:'Note (optional, only administrators see it)',type:'textarea',maxLength:500},
  ],'Keep order');
  if(!values)return false;
  const result=await api(`/api/admin/orders/${encodeURIComponent(orderId)}/keep-order`,{method:'POST',body:JSON.stringify({reason:values.reason,requestedAt,note:String(values.note||'').trim()})});
  status(`${orderId} is kept. Cancellation request ${result.resolution}; no refund was made.${result.auditRecorded===false?' Warning: the audit log entry could not be saved.':''}`);
  return true;
}
function cancellationRequestMarkup(order){const request=order.cancellationRequest;if(!request)return closedCancellationMarkup(order);const fee=Number(request.feeDue||0);return `<div class="order-cancellation"><strong>Customer cancellation requested</strong><span>Status: ${escapeText(request.status)} | Fee: Rs ${escapeText(fee)} (${request.feePaid===true?'paid':'due'})</span>${collectedFeeReminder(order)}${fee>0&&request.feePaid!==true&&request.status==='requested'?`<div class="actions"><button class="success" data-action="mark-cancellation-fee-paid" data-id="${escapeText(order.id)}">Collect Rs ${escapeText(fee)} fee</button></div>`:''}${canKeepOrder(order)?`<div class="actions"><button class="success" data-action="keep-order" data-id="${escapeText(order.id)}" data-requested="${escapeText(request.requestedAt||'')}">Keep order</button></div>`:''}</div>`;}
function refundRequestMarkup(order){
  const request=order.refundRequest;if(!request)return '';
  const amount=Number(request.amount||0)/100;
  const amountText=Number.isFinite(amount)?rupeesText(amount):'-';
  const provider=request.razorpayRefundId?` | Razorpay: ${escapeText(request.razorpayRefundId)}`:'';
  const messages={
    submitting:'Submitting full refund to Razorpay. Do not retry.',
    submitted:'Full refund submitted. Fulfillment is on hold until Razorpay confirms it.',
    processing:'Refund is processing. Fulfillment remains on hold.',
    uncertain:'Refund outcome is uncertain. Verify Razorpay before any retry.',
    failed:'Refund failed. Resolve the Razorpay issue, then use Retry Refund & Cancel.',
    processed:'Full refund confirmed by Razorpay.',
  };
  const message=messages[request.status]||'Refund status requires review.';
  return `<div class="order-cancellation"><strong>Refund ₹${escapeText(amountText)} — ${escapeText(String(request.status||'review').replaceAll('_',' '))}</strong><span>${escapeText(message)}${provider}</span></div>`;
}
function exchangeRequestsMarkup(order){return (order.exchangeRequests||[]).map(request=>{const actions=[];if(request.status==='requested')actions.push(`<button class="success" data-action="exchange-status" data-order-id="${escapeText(order.id)}" data-id="${escapeText(request.id)}" data-value="approved">Approve & reserve ${escapeText(request.targetSize)}</button>`,`<button class="danger" data-action="exchange-status" data-order-id="${escapeText(order.id)}" data-id="${escapeText(request.id)}" data-value="rejected">Reject</button>`);if(request.status==='approved'&&request.feePaid!==true)actions.push(`<button class="success" data-action="mark-exchange-fee-paid" data-order-id="${escapeText(order.id)}" data-id="${escapeText(request.id)}">Collect Rs ${escapeText(request.feeDue)} fee</button>`);if(request.status==='approved')actions.push(`<button class="success" data-action="exchange-status" data-order-id="${escapeText(order.id)}" data-id="${escapeText(request.id)}" data-value="completed">Complete exchange</button>`,`<button class="danger" data-action="exchange-status" data-order-id="${escapeText(order.id)}" data-id="${escapeText(request.id)}" data-value="rejected">Reject & release stock</button>`);return `<div class="order-cancellation"><strong>Exchange: ${escapeText(request.sourceSize)} to ${escapeText(request.targetSize)}</strong><span>Status: ${escapeText(request.status)} | Fee: Rs ${escapeText(request.feeDue)} (${request.feePaid===true?'paid':'due'})</span>${actions.length?`<div class="actions">${actions.join('')}</div>`:''}</div>`;}).join('');}
function renderOrdersView(){
  const filtered=currentOrders;
  const {page,pageSize,total}=orderMeta.pagination;
  const first=total?(page-1)*pageSize+1:0,last=total?first+filtered.length-1:0;
  const filters=`<section class="order-filters${orderFiltersOpen?'':' folded'}" aria-label="Order filters"><label>Order status<select data-order-filter="status">${orderStatusOptions(orderMeta.facets.statuses||[],orderFilters.status)}</select></label><label>Payment status<select data-order-filter="payment">${filterOptions(orderMeta.facets.paymentStatuses||[],orderFilters.payment)}</select></label><label>Fulfillment<select data-order-filter="fulfillment"><option value="all"${orderFilters.fulfillment==='all'?' selected':''}>All</option><option value="required"${orderFilters.fulfillment==='required'?' selected':''}>Customer orders</option><option value="test"${orderFilters.fulfillment==='test'?' selected':''}>Payment tests</option></select></label>${orderDateMarkup(orderFilters)}<label>Per page<select data-order-page-size>${ORDER_PAGE_SIZES.map(size=>`<option value="${size}"${size===orderPageSize?' selected':''}>${size}</option>`).join('')}</select></label><div class="order-filter-summary"><button type="button" class="secondary phone-toggle" data-action="order-filters-toggle" aria-expanded="${orderFiltersOpen}">Filters${activeFilterCount(orderFilters)?` (${activeFilterCount(orderFilters)})`:''}</button><span>Showing <strong>${first}–${last}</strong> of ${total} orders</span><button class="secondary" data-action="clear-order-filters">Clear filters</button></div></section>`;
  const cards=filtered.map(order=>{
    const paymentTest=order.isPaymentTestOrder===true||order.fulfillmentRequired===false;
    const tone=statusTone(order.status);
    const address=order.address||{};
    const cancellation=cancellationSummaryMarkup(order,order.cancellationRequest&&!requestOnCardFace(order)?collectedFeeReminder(order):'');
    const codDue=Number(order.codAmountDue||order.grandTotal||0);
    const collectButton=!paymentTest&&order.paymentMethod==='cod'&&order.paymentStatus==='pending'&&order.status!=='cancelled'?`<button class="success" data-action="mark-cod-paid" data-id="${escapeText(order.id)}">Collect Rs ${escapeText(codDue)} COD Balance</button>`:'';
    const lateFeeButton=!paymentTest&&Number(order.tryAtHomeLateFeeDue||0)>0&&order.tryAtHomeLateFeePaid!==true?`<button class="success" data-action="mark-try-home-late-fee-paid" data-id="${escapeText(order.id)}">Collect Rs ${escapeText(order.tryAtHomeLateFeeDue)} Late Fee</button>`:'';
    const tryHomeSummary=Number(order.tryAtHomeFee||0)>0?`<div class="order-cancellation"><strong>Try at Home</strong><span>Initial fee: Rs ${escapeText(order.tryAtHomeFee)}${Number(order.tryAtHomeLateFeeDue||0)>0?` | Late fee: Rs ${escapeText(order.tryAtHomeLateFeeDue)} (${order.tryAtHomeLateFeePaid===true?'paid':'due'})`:''}</span></div>`:'';
    const trackingAllowed=!paymentTest&&['confirmed','preparing','packed','out_for_delivery','delivered'].includes(order.status);
    const trackingButton=trackingAllowed&&order.cancellationRequest?.status!=='requested'?'<button class="secondary" data-action="save-tracking-id" data-id="'+escapeText(order.id)+'">'+(order.trackingId?'Edit Tracking ID':'Add Tracking ID')+'</button>':'';
    const trackingSummary=trackingAllowed&&order.trackingId?'<div class="order-cancellation"><strong>Courier tracking ID</strong><span>'+escapeText(order.trackingId)+'</span><small>Customer sees it on Track Order with a Track on DTDC link.</small></div>':'';
    const receiptButton=order.status==='delivered'&&!paymentTest?'<button class="secondary" data-action="download-order-receipt" data-id="'+escapeText(order.id)+'">Payment Receipt (PDF)</button>':'';
    const taxButtons=gstInvoiceReady&&!paymentTest&&['packed','out_for_delivery','delivered'].includes(order.status)?'<button class="secondary" data-action="issue-gst-invoice" data-id="'+escapeText(order.id)+'">Issue GST Invoice</button><button class="secondary" data-action="download-gst-invoice" data-id="'+escapeText(order.id)+'">Download GST Invoice</button>':'';
    const accountButton=order.orderSource==='manual'?`<button class="secondary" data-action="${String(order.userId||'').startsWith('manual_')?'link-manual-order':'unlink-manual-order'}" data-id="${escapeText(order.id)}">${String(order.userId||'').startsWith('manual_')?'Link to customer account':'Unlink'}</button>`:'';
    const labelButton=labelSkipReason(order)?'':'<button class="secondary" data-action="print-label" data-id="'+escapeText(order.id)+'">Print Label</button>';
    const actions=paymentTest?'<p class="payment-test-note">Payment validation record only. Do not pack, dispatch, deliver, or adjust fashion inventory.</p>':`<div class="actions">${accountButton}${receiptButton}${taxButtons}${trackingButton}${labelButton}${collectButton}${moneyBalanceButtons(order)}${lateFeeButton}${orderActions(order).map(next=>orderActionButton(order,next)).join('')}</div>`;
    const codAdvance=order.paymentMethod==='cod'&&Number(order.codAdvanceAmount||0)>0?`<div class="order-cancellation"><strong>COD advance</strong><span>Rs ${escapeText(order.codAdvanceAmount)} online ${order.codAdvancePaid===true?'paid':'pending'} | Rs ${escapeText(codDue)} due at delivery</span></div>`:'';
    return `<article class="card order-card order-tone-${tone}">${paymentTest?'<div class="payment-test-banner"><strong>TEST</strong><strong>NO FULFILLMENT REQUIRED</strong></div>':''}<div class="order-heading"><div><small>Order reference</small><h3>${escapeText(order.id)}</h3><span class="muted">${orderTimeMarkup(orderPlacedTime(order))}</span>${orderPaidMarkup(order)}</div><div class="order-heading-status">${statusBadge(order.status)}<strong>₹${escapeText(order.grandTotal)}</strong>${balanceBadge(order)}${supplierBillBadge(order.supplierBill)}</div></div>${paymentTest?'':orderTimelineMarkup(order)}<div class="order-customer"><div><small>Customer</small><strong>${escapeText(address.name||'-')}</strong>${phoneMarkup(address.phone)}${address.alternatePhone?phoneMarkup(address.alternatePhone,'Alt: '):''}${whatsAppContact(address.phone)}</div><div><small>Delivery address</small><strong>${escapeText(titleCaseAddress(address.street||'-'))}</strong><span>${escapeText([titleCaseAddress(address.city),titleCaseAddress(address.state),address.pincode].filter(Boolean).join(', '))}</span></div><div><small>Payment</small>${paymentBadge(order)}<span>${escapeText(order.paymentDisplayLabel||String(order.paymentMethod||'').toUpperCase())}</span>${order.paymentCollectionMethod?`<span>${escapeText(order.paymentCollectionMethod==='upi_at_delivery'?'UPI at delivery':'Cash')} · ${istTime(order.paymentCollectedAt)}</span>`:''}</div></div><div class="order-items"><h4>Products</h4>${(order.items||[]).map(orderItemMarkup).join('')||'<p class="muted">No item details recorded.</p>'}</div>${orderGstMarkup(order)}${codAdvance}${moneyBalanceMarkup(order)}${tryHomeSummary}${cancellation}${trackingSummary}${actions}</article>`;
  }).join('');
  byId('content').innerHTML=`<h2>Recent orders</h2>${filters}<div class="grid">${cards||'<p>No orders match the selected filters.</p>'}</div>${orderPagerMarkup()}`;
  const createButton=document.createElement('button');createButton.className='success';createButton.dataset.action='create-manual-order';createButton.textContent='Create Manual Order';
  byId('content').querySelector('h2').after(createButton);
  byId('content').querySelectorAll('.order-card').forEach(card=>{
    const order=filtered.find(item=>item.id===card.querySelector('h3')?.textContent);
    if(!order)return;
    if(order.paymentStatus==='pending'&&order.status==='payment_pending'&&['external_pending','upi','card'].includes(order.paymentMethod)){
      const button=document.createElement('button');button.className='success';button.dataset.action='manual-order-payment';button.dataset.id=order.id;button.textContent='Verify Direct QR / Bank Payment';
      card.querySelector(':scope > .actions')?.appendChild(button);
    }
    if(canEditOrderAddress(order)){
      const button=document.createElement('button');button.className='secondary';button.dataset.action='edit-order';button.dataset.id=order.id;button.textContent='Edit';
      card.querySelector(':scope > .actions')?.appendChild(button);
    }
    card.insertAdjacentHTML('beforeend',orderHistoryMarkup(order));
    if(order.paymentMethod==='cashfree'){
      const refund=order.refundRequest&&order.refundRequest.provider==='cashfree'?order.refundRequest:null;
      const info=document.createElement('p');info.className='muted';
      info.textContent='Cashfree payment'+(order.cashfreePaymentId?' '+order.cashfreePaymentId:'')+(refund?' · refund '+refund.status+(refund.attempt>1?' (attempt '+refund.attempt+')':''):'');
      card.appendChild(info);
      const bar=card.querySelector(':scope > .actions');
      const inFlight=refund&&['submitting','submitted','processing','uncertain'].includes(refund.status);
      if(bar&&order.paymentStatus==='paid'&&order.status!=='delivered'&&!inFlight){const refundButton=document.createElement('button');refundButton.className='danger';refundButton.dataset.action='cashfree-refund';refundButton.dataset.id=order.id;refundButton.textContent='Refund via Cashfree';bar.appendChild(refundButton);}
      if(bar&&order.paymentStatus==='paid'&&canEditOrderAddress(order)){const replaceButton=document.createElement('button');replaceButton.className='danger';replaceButton.dataset.action='cancel-replace-order';replaceButton.dataset.id=order.id;replaceButton.textContent='Cancel (no refund) & replace';bar.appendChild(replaceButton);}
      if(bar&&order.paymentStatus!=='paid'&&order.paymentStatus!=='refunded'&&order.paymentStatus!=='transferred'){const verifyButton=document.createElement('button');verifyButton.className='secondary';verifyButton.dataset.action='cashfree-payment-check';verifyButton.dataset.id=order.id;verifyButton.textContent='Check payment with Cashfree';bar.appendChild(verifyButton);}
      if(bar&&inFlight){const checkButton=document.createElement('button');checkButton.className='secondary';checkButton.dataset.action='cashfree-refund-check';checkButton.dataset.id=order.id;checkButton.textContent='Check Cashfree refund status';bar.appendChild(checkButton);}
    }
    if(order.externalPayment){
      const detail=document.createElement('p');detail.className='muted';
      detail.textContent=`External ${order.externalPayment.method} · Paid ${order.externalPayment.paymentDate} · Ref ${order.externalPayment.reference}`;
      card.appendChild(detail);
      const returned=order.externalRefund;
      if(returned){
        const note=document.createElement('p');note.className='muted';
        note.textContent=`Refunded Rs ${Number(returned.amountPaise||0)/100} by ${externalRefundMethodLabel(returned.method)} on ${returned.refundDate} · Ref ${returned.reference}`;
        card.appendChild(note);
      }
      if(canRefundExternalOrder(order)){
        const refundButton=document.createElement('button');refundButton.className='danger';refundButton.dataset.action='external-refund-cancel';refundButton.dataset.id=order.id;
        refundButton.textContent=`Refund ₹${Number((order.paymentSummary?.paidPaise??order.externalPayment.amountPaise)||0)/100} & Cancel`;
        card.querySelector(':scope > .actions')?.appendChild(refundButton);
      }
    }
  });
  byId('content').querySelectorAll('.order-card').forEach(card=>{const order=filtered.find(item=>item.id===card.querySelector('h3')?.textContent);if(!order)return;const marker=card.querySelector('.actions')||card.lastElementChild;marker?.insertAdjacentHTML('beforebegin',(requestOnCardFace(order)?cancellationRequestMarkup(order):'')+refundRequestMarkup(order)+exchangeRequestsMarkup(order));});
  orderAllMatching=null;
  addBulkControls('orders',ORDER_BULK_STATUSES,'.order-card');
  byId('content').querySelector('.bulk-toolbar').insertAdjacentHTML('afterend','<p id="order-select-banner" class="order-select-banner" role="status" hidden></p>');
  syncBulkSelectionUi('orders');
  byId('content').querySelector('h2').insertAdjacentHTML('afterend',orderSummaryMarkup(orderMeta,orderFilters));
  if(currentExternalPaymentReport)renderExternalPaymentReport(currentExternalPaymentReport);
  byId('content').querySelectorAll('.order-card').forEach(card=>{const order=filtered.find(item=>item.id===card.querySelector('h3')?.textContent);if(order)markPrimaryAction(card,order);});
  byId('content').querySelectorAll('.order-card').forEach(groupDestructiveActions);
  if(orderView==='list')byId('content').querySelectorAll('.order-card').forEach(card=>{const order=filtered.find(item=>item.id===card.querySelector('h3')?.textContent);if(order)addOrderRow(card,order);});
  drawOrderPins();
}
// Quick filters and the view switch sit in the pinned bar with the search, so they stay in reach while scrolling.
function drawOrderPins(){
  const pins=byId('order-pins');
  const chosen=ORDER_QUICK_FILTERS.some(([key])=>key===orderFilters.quick)?1:0;
  pins.innerHTML=`<button type="button" class="secondary chips-toggle" data-action="order-chips-toggle" aria-expanded="${orderChipsOpen}">Filters${chosen?` (${chosen})`:''}</button>`+orderChipsMarkup(orderMeta.counts,orderFilters.quick)+orderViewMarkup(orderView);
  pins.classList.toggle('folded',!orderChipsOpen);
  pins.hidden=false;
}
function hideOrderPins(){const pins=byId('order-pins');pins.hidden=true;pins.innerHTML='';}
async function orderBarAction(button){
  const {action,quick,view}=button.dataset;
  if(action==='order-quick'){orderChipsOpen=false;await openOrderShortcut({quick:orderFilters.quick===quick?'':quick});}
  if(action==='order-view'){orderView=view==='list'?'list':'cards';try{localStorage.setItem(ORDER_VIEW_KEY,orderView);}catch{}renderOrdersView();}
}
byId('order-pins').addEventListener('click',async event=>{
  const button=event.target.closest('[data-action]'); if(!button)return;
  if(button.dataset.action==='order-chips-toggle'){orderChipsOpen=!orderChipsOpen;drawOrderPins();return;}
  button.disabled=true; error(''); status('');
  try{
    await orderBarAction(button);
    if(byId('content').getBoundingClientRect().top<0)byId('content').scrollIntoView(); // start of the new list
  }catch(cause){error(cause.message);byId('app-error').scrollIntoView({block:'center'});}
  finally{button.disabled=false;}
});
// Lists scroll to just below the pinned bar, whatever its height is.
if(window.ResizeObserver)new ResizeObserver(([entry])=>document.documentElement.style.setProperty('--admin-bar-h',`${Math.ceil(entry.target.offsetHeight)}px`)).observe(document.querySelector('.admin-bar'));
// Cancel and refund buttons sit behind "More", away from the everyday steps.
const DESTRUCTIVE_ACTIONS='[data-action="refund-cancel"],[data-action="external-refund-cancel"],[data-action="cashfree-refund"],[data-action="cancel-replace-order"],[data-action="order-status"][data-value="cancelled"]';
function groupDestructiveActions(card){
  const bar=card.querySelector(':scope > .actions');
  const risky=bar?[...bar.querySelectorAll(':scope > button')].filter(button=>button.matches(DESTRUCTIVE_ACTIONS)):[];
  if(!risky.length)return;
  const menu=document.createElement('details');
  menu.className='more-actions';
  menu.innerHTML='<summary>More ▾</summary><div></div>';
  menu.querySelector('div').append(...risky);
  bar.appendChild(menu);
}
// A compact row above the card; the card stays hidden until the row is tapped.
function addOrderRow(card,order){
  const entry=document.createElement('div');
  entry.className=`order-entry order-tone-${statusTone(order.status)}`;
  card.before(entry);
  const row=document.createElement('div');
  row.className='order-row';
  const open=expandedOrders.has(order.id);
  const test=order.isPaymentTestOrder===true||order.fulfillmentRequired===false;
  const tracking=order.trackingId?`<span class="order-row-tracking">${escapeText(order.trackingId)}</span>`:order.needsTracking?'<span class="status-badge tone-rose">Missing</span>':'';
  row.innerHTML=`<button type="button" class="order-row-main" data-action="order-row" data-id="${escapeText(order.id)}" aria-expanded="${open}"><strong class="order-row-ref">${escapeText(order.id)}</strong><span class="order-row-date">${escapeText(istDateTime(orderPlacedTime(order)))}</span><span class="order-row-customer">${escapeText(order.address?.name||'-')}</span><strong class="order-row-amount">₹${escapeText(order.grandTotal)}</strong></button><span class="order-row-badges">${test?'<span class="status-badge tone-slate">TEST</span>':''}${statusBadge(order.status)}${paymentBadge(order)}${tracking}</span><div class="order-row-next"></div>`;
  const select=card.querySelector(':scope > .bulk-select');
  if(select)row.prepend(select);
  const next=card.querySelector(':scope > .actions > [data-primary]'); // a copy, so it does exactly what the card's does
  const slot=row.querySelector('.order-row-next');
  if(next)slot.append(next.cloneNode(true));
  else if(order.cancellationRequest?.status==='requested')slot.innerHTML='<span class="order-row-alert">Cancellation requested</span>';
  card.hidden=!open;
  entry.append(row,card);
}
function setOrderExpanded(entry,id,open){
  const card=entry.querySelector('.order-card'),toggle=entry.querySelector('.order-row-main');
  card.hidden=!open;
  toggle?.setAttribute('aria-expanded',String(open));
  if(open)expandedOrders.add(id);else expandedOrders.delete(id);
}
function activeFilterCount(filters){
  return ['status','payment','fulfillment','range'].filter(key=>filters[key]!==DEFAULT_ORDER_FILTERS[key]).length;
}
function orderViewMarkup(view){
  const button=(value,label)=>`<button type="button" data-action="order-view" data-view="${value}" aria-pressed="${view===value}">${label}</button>`;
  return `<div class="order-view" role="group" aria-label="Order view">${button('cards','Cards')}${button('list','List')}</div>`;
}
function renderExternalPaymentReport(report){
  const section=document.createElement('section');section.className='order-filters';section.setAttribute('aria-label','External payment reconciliation');
  const count=Number(report?.count||0),amount=Number(report?.amountPaise||0)/100;
  const rows=Array.isArray(report?.payments)?report.payments:[];
  section.className='order-filters external-report'+(externalReportOpen?'':' folded');
  section.innerHTML=`<button type="button" class="secondary phone-toggle external-toggle" data-action="external-report-toggle" aria-expanded="${externalReportOpen}">External payments: ${escapeText(count)} · Rs ${escapeText(amount.toFixed(2))}</button><label>External payment month<input type="month" data-external-payment-month value="${escapeText(externalPaymentMonth)}"></label><div class="order-filter-summary"><strong>${escapeText(count)} verified payments · Rs ${escapeText(amount.toFixed(2))}${Number(report?.refundedPaise||0)>0?` · Refunded Rs ${escapeText((Number(report.refundedPaise)/100).toFixed(2))}`:''}</strong><small>${escapeText(report?.notice||'Operational reconciliation only.')}</small></div><details><summary>View payment references</summary><table><thead><tr><th>Payment date</th><th>Order</th><th>Customer</th><th>Method</th><th>Amount</th><th>Reference</th><th>Refunded</th></tr></thead><tbody>${rows.map(item=>`<tr><td>${escapeText(item.paymentDate)}</td><td>${escapeText(item.orderId)}</td><td>${escapeText(item.customer||'-')}</td><td>${escapeText(item.method)}${item.kind==='balance'?' (balance payment)':''}</td><td>Rs ${escapeText((Number(item.amountPaise||0)/100).toFixed(2))}</td><td>${escapeText(item.reference)}</td><td>${item.refundedPaise?escapeText(`Rs ${(Number(item.refundedPaise)/100).toFixed(2)} · ${item.refundDate} · ${externalRefundMethodLabel(item.refundMethod)} · ${item.refundReference}`):'-'}</td></tr>`).join('')}</tbody></table>${rows.length?'':'<p>No external payments recorded for this month.</p>'}${Array.isArray(report?.returns)&&report.returns.length?`<p>Returned to customers this month: Rs ${escapeText((Number(report.returnedPaise||0)/100).toFixed(2))} (${report.returns.map(item=>escapeText(`${item.orderId} · ${item.returnDate} · ${externalRefundMethodLabel(item.method)} · ${item.reference}`)).join('; ')})</p>`:''}</details>`;
  byId('content').querySelector('[data-action="create-manual-order"]').after(section);
}
function auditMoney(value){const amount=Number(value||0);return `Rs ${Number.isFinite(amount)?amount.toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2}):'0.00'}`;}
function renderBillingAudit(report){
  if(report?.mode!=='read_only_preview'||report?.financialReportApproved!==false)throw new Error('Unexpected billing release mode; preview not available.');
  const summary=report?.summary||{};
  const metrics=[
    ['Delivered orders',summary.deliveredOrders||0],
    ['Items sold',summary.itemsSold||0],
    ['Estimated delivered-order value',auditMoney(summary.deliveredOrderValueEstimate)]
  ];
  byId('content').innerHTML=`<section class="audit-hero"><div><p class="audit-eyebrow">Admin-only operational preview</p><h2>Delivered Order Activity</h2><p>Operational estimates only. Not a financial statement, tax report, verified purchase record, or GST credit calculation.</p></div><label>Month<input type="month" data-billing-month value="${escapeText(report?.month||billingMonth)}"></label></section><p class="audit-warning"><strong>Read-only preview.</strong> Supplier-bill uploads, downloads, financial reporting and PDF exports are disabled until the full audit passes verification.</p><section class="audit-kpis">${metrics.map(([label,value])=>`<article><span>${escapeText(label)}</span><strong>${escapeText(value)}</strong></article>`).join('')}</section><p class="muted audit-note">${escapeText(report?.notice||'Operational information only, not an accounting or tax report.')}</p>`;
}
function applicationTransitions(status){return {SUBMITTED:['UNDER_REVIEW'],UNDER_REVIEW:['APPROVED','REJECTED'],APPROVED:['ACTIVE'],ACTIVE:['SUSPENDED'],SUSPENDED:['ACTIVE'],REJECTED:['UNDER_REVIEW']}[status]||[];}
function productTransitions(status){return {SUBMITTED:['UNDER_REVIEW'],UNDER_REVIEW:['APPROVED','REJECTED'],APPROVED:['PUBLISHED'],PUBLISHED:['APPROVED']}[status]||[];}
function productRequestTransitions(status){return {SUBMITTED:['UNDER_REVIEW'],UNDER_REVIEW:['APPROVED','REJECTED']}[status]||[];}
const SHOP_GST_LABELS={unknown:'GST not set',registered:'GST registered',not_registered:'No GST'};
const SHOP_GST_FLAGS={added:'GST added at checkout',unpublished:'Unpublished: price + GST is above MRP',no_rate:'No change: GST Verification Required',no_gst_due:'No change: 0% GST'};
function shopGstBadge(item){
  if(item.gstStatus==='registered')return `<p class="gst-badge gst-set"><strong>GST ✓</strong> ${escapeText(item.gstin||'GSTIN not entered')}</p>`;
  if(item.gstStatus==='not_registered')return `<p class="gst-badge gst-missing"><strong>No GST</strong> | ${item.gstPricingAppliedAt?'GST added at checkout since '+escapeText(String(item.gstPricingAppliedAt).slice(0,10)):'nothing changed for customers yet'}</p>`;
  return '<p class="gst-badge"><strong>GST not set</strong></p>';
}
function shopGstButtons(item){
  const id=escapeText(item.id);
  const preview=item.gstStatus==='not_registered'?`<button class="secondary" data-action="preview-shop-gst" data-id="${id}">${item.gstPricingAppliedAt?'View GST prices':'Preview GST prices'}</button>`:'';
  return `<button class="secondary" data-action="shop-gst" data-id="${id}">Set shop GST</button>${preview}`;
}
async function editShopGst(id){
  const item=currentVendors.find(store=>store.id===id);if(!item)throw new Error('Store details are no longer available. Refresh and try again.');
  const values=await formDialog('Shop GST: '+item.shopName,[
    {name:'gstStatus',label:'GST status',type:'select',required:true,value:item.gstStatus||'unknown',options:Object.entries(SHOP_GST_LABELS).map(([value,label])=>({value,label})),
      help:'Customers never see this label or the GSTIN. "No GST" changes nothing until you preview and apply. Choosing anything else removes the added GST and republishes at once.'},
    {name:'gstin',label:'GSTIN (optional)',value:item.gstin||'',maxLength:15,help:'15 characters. Leave empty for a shop with no GST.'},
  ],'Save');
  if(!values)return;
  await api(`/api/admin/vendors/${encodeURIComponent(id)}/gst`,{method:'PATCH',body:JSON.stringify({gstStatus:values.gstStatus,gstin:String(values.gstin||'').trim()})});
  status(item.shopName+': shop GST saved.');
  if(values.gstStatus==='not_registered'&&!item.gstPricingAppliedAt){await showShopGstPreview(id);return;}
  await loadTab('vendors');
}
async function showShopGstPreview(id){
  const preview=(await api(`/api/admin/vendors/${encodeURIComponent(id)}/gst-preview`)).preview;
  const money=paise=>'Rs '+(paise/100).toFixed(2);
  const live=Boolean(preview.gstPricingAppliedAt),summary=preview.summary;
  const rows=preview.products.map(item=>`<tr><td>${escapeText(item.name)}${item.status==='PUBLISHED'?'':' <small>('+escapeText(item.status)+')</small>'}</td><td>${escapeText(item.options.join(', '))}</td><td>${money(item.shopPricePaise)}</td><td>${money(item.currentPricePaise)}</td><td>${item.gstRate===null?'Not set':escapeText(item.gstRate)+'%'}</td><td>${money(item.mrpPaise)}</td><td>${item.gstAddedPaise?'+'+money(item.gstAddedPaise):'-'}</td><td><strong>${item.flag==='unpublished'?'<s>'+money(item.checkoutPricePaise)+'</s>':money(item.checkoutPricePaise)}</strong></td><td>${escapeText(SHOP_GST_FLAGS[item.flag]??item.flag)}</td></tr>`).join('');
  const actions=live?'<button class="secondary" data-action="cancel-shop-gst">Back to shops</button>':`<button class="success" data-action="apply-shop-gst" data-id="${escapeText(id)}">Apply</button><button class="secondary" data-action="cancel-shop-gst">Cancel</button>`;
  byId('content').innerHTML=`<h2>Checkout GST: ${escapeText(preview.shopName)}</h2><p>${live?'This is live.':'Nothing has changed yet. Check the list, then Apply.'} The website keeps showing today\'s price. GST is added to it at checkout. A product whose price + GST is above MRP is unpublished until its price or MRP is changed. The shop price stays as it is, and orders already placed do not change.</p><p class="muted">${summary.products} products | ${summary.added} get GST at checkout | <strong>${summary.unpublished} ${live?'are':'will be'} unpublished</strong> | ${summary.no_rate} without a GST rate</p><div class="actions">${actions}</div><table><thead><tr><th>Product</th><th>Variant</th><th>Shop price</th><th>Website price</th><th>GST rate</th><th>MRP</th><th>GST at checkout</th><th>Customer pays</th><th>Note</th></tr></thead><tbody>${rows||'<tr><td colspan="9">This shop has no products.</td></tr>'}</tbody></table>`;
}
function renderVendors(items){
  currentVendors=Array.isArray(items)?items:[]; const f=adminFilters.vendors;
  const filtered=currentVendors.filter(item=>matchesAdminSearch(item,['shopName','ownerName','registeredEmail','registeredMobile','address','city','pincode','description','category','id'])&&(f.status==='all'||item.status===f.status)&&(f.category==='all'||item.category===f.category)&&(f.gst==='all'||(item.gstStatus||'unknown')===f.gst));
  const gstFilter=`<label>Shop GST<select data-admin-filter="gst">${[['all','All'],...Object.entries(SHOP_GST_LABELS)].map(([value,label])=>`<option value="${value}"${f.gst===value?' selected':''}>${label}</option>`).join('')}</select></label>`;
  const controls=[adminSelect('Status','status',currentVendors.map(item=>item.status),f.status),adminSelect('Category','category',currentVendors.map(item=>item.category),f.category),gstFilter];
  byId('content').innerHTML=`<h2>Shop applications</h2><div class="actions"><button class="success" data-action="create-store">Create Local Store</button></div>${adminFilterBar('Shop application filters',controls,filtered.length,currentVendors.length)}<div class="grid">${filtered.map(item=>`<article class="card"><h3>${escapeText(item.shopName)}</h3><small>${escapeText(item.id)}</small><p>${escapeText(item.ownerName)} / ${escapeText(item.registeredEmail)} / ${escapeText(item.registeredMobile)}</p><p class="muted">${escapeText(item.address)}, ${escapeText(item.city)} ${escapeText(item.pincode)} - ${escapeText(item.description)}</p>${item.rejectionReason?`<p class="error">${escapeText(item.rejectionReason)}</p>`:''}<strong>${escapeText(item.status)}</strong>${shopGstBadge(item)}<div class="actions">${whatsAppContact(item.registeredMobile, 'WhatsApp Shop Owner')}<button data-action="edit-store" data-id="${escapeText(item.id)}">Edit Store</button>${shopGstButtons(item)}${applicationTransitions(item.status).map(status=>`<button class="${['REJECTED','SUSPENDED'].includes(status)?'danger':'success'}" data-action="vendor" data-id="${escapeText(item.id)}" data-value="${status}">${escapeText(status.replaceAll('_',' '))}</button>`).join('')}</div></article>`).join('')||'<p>No shop applications match the current search and filters.</p>'}</div>`;
}
function gstMissingBanner(items){const missing=items.filter(item=>item.gst&&item.gst.status!=='set').length;return missing?'<p class="gst-banner"><strong>'+missing+' product'+(missing===1?'':'s')+' on this page ha'+(missing===1?'s':'ve')+' no GST set.</strong> Tick the products, choose <em>Set GST / HSN</em> in the bulk action list and save once.</p>':'';}
function renderShopProducts(items,applications=shopProductStores){
  const stores=shopProductPagination.filters.shops||[];
  const storeMap=new Map([...applications.map(item=>[item.id,item.shopName||item.id]),...stores.map(item=>[item.id,item.name])]);
  const f=adminFilters['shop-products'];
  const filtered=items;
  const page=shopProductPagination.page;
  const totalPages=shopProductPagination.totalPages;
  const startItem=shopProductPagination.total?(page-1)*shopProductPagination.pageSize+1:0;
  const endItem=Math.min(page*shopProductPagination.pageSize,shopProductPagination.total);
  const sizeOptions=[10,25,50,100].map(size=>'<option value="'+size+'"'+(shopProductPagination.pageSize===size?' selected':'')+'>'+size+'</option>').join('');
  const paginationNav='<nav class="actions product-pagination" aria-label="Product pages">'
    +'<button class="secondary" data-action="shop-products-page" data-page="1"'+(page<=1?' disabled':'')+'>First</button>'
    +'<button class="secondary" data-action="shop-products-page" data-page="'+Math.max(1,page-1)+'"'+(page<=1?' disabled':'')+'>Previous</button>'
    +'<span>Page <strong>'+page+'</strong> of <strong>'+totalPages+'</strong></span>'
    +'<button class="secondary" data-action="shop-products-page" data-page="'+Math.min(totalPages,page+1)+'"'+(page>=totalPages?' disabled':'')+'>Next</button>'
    +'<button class="secondary" data-action="shop-products-page" data-page="'+totalPages+'"'+(page>=totalPages?' disabled':'')+'>Last</button>'
    +'<label>Products per page <select data-shop-products-page-size>'+sizeOptions+'</select></label></nav>';
  const options=['<option value="all"'+(shopProductFilter==='all'?' selected':'')+'>All Shops</option>',...stores.map(store=>`<option value="${escapeText(store.id)}"${shopProductFilter===store.id?' selected':''}>${escapeText(store.name)}</option>`)].join('');
  const extra=[adminSelect('Status','status',shopProductPagination.filters.statuses||[],f.status),adminSelect('Category','category',shopProductPagination.filters.categories||[],f.category)].join('');
  byId('content').innerHTML=`<h2>Shop product submissions</h2><div class="actions"><button class="success" data-action="create-shop-product">Add Product for Local Store</button><button class="success" data-action="bulk-shop-products">Bulk Upload CSV</button><button class="secondary" data-action="download-product-template">Download CSV Template</button><button class="secondary" data-action="download-colour-product-template">Download Colour CSV Template</button><button class="secondary" data-action="download-gst-review">Download GST Research CSV</button><button class="secondary" data-action="approve-official-watch-rates">Approve source-backed Casio rates</button><button class="secondary" data-action="upload-gst-review">Upload Approved GST CSV</button></div><section class="order-filters" aria-label="Shop product filters"><label>Shop<select data-shop-product-filter>${options}</select></label>${extra}<div class="order-filter-summary"><span><strong>${startItem}–${endItem}</strong> of ${shopProductPagination.total} matching products (${shopProductPagination.globalTotal} in catalogue)</span></div></section>${gstMissingBanner(filtered)}${paginationNav}<div class="grid">${filtered.map(item=>`<article class="card"><div class="inventory-product-heading">${inventoryThumbnail(item)}<div><h3>${escapeText(item.name)}</h3><small>${escapeText(storeMap.get(item.applicationId)||item.applicationId)} · ${escapeText(item.id)}</small></div></div><p>${escapeText(item.category)} | Store price Rs ${escapeText((item.pricePaise/100).toFixed(2))} | Customer price Rs ${escapeText(((item.customerPricePaise??item.pricePaise)/100).toFixed(2))} | Commission ${escapeText(((item.commissionBasisPoints??500)/100).toFixed(2))}% ${item.commissionOverrideBasisPoints==null?'(default)':'(custom)'} (Rs ${escapeText(((item.commissionPaise??0)/100).toFixed(2))})${item.gstAddedPaise?' | + GST Rs '+escapeText((item.gstAddedPaise/100).toFixed(2))+' at checkout (shop has no GST)':''}${item.gstHidden?' | <strong>UNPUBLISHED: price + GST is above MRP</strong>':''} | total stock ${escapeText(item.inventory)}</p>${gstBadge(item.gst)}${item.gtin||item.mpn?'<p class="muted">'+(item.mpn?'Model '+escapeText(item.mpn):'')+(item.gtin&&item.mpn?' | ':'')+(item.gtin?'Barcode '+escapeText(item.gtin):'')+'</p>':''}${item.tryAtHomeEnabled===true?'<p><strong>Try at Home enabled</strong> | two sizes | Rs 50 initial fee | 15-minute decision window</p>':''}<p>${(item.variants||[]).map(variant=>`${escapeText(variant.size)}: <strong>${escapeText(variant.inventory)}</strong>`).join(' · ')}</p><p class="muted">${escapeText(item.description)}</p>${item.rejectionReason?`<p class="error">${escapeText(item.rejectionReason)}</p>`:''}<strong>${escapeText(item.status)}</strong><div class="actions"><button data-action="edit-shop-product" data-id="${escapeText(item.id)}" data-name="${escapeText(item.name)}" data-description="${escapeText(item.description)}" data-price="${escapeText((item.pricePaise/100).toFixed(2))}" data-original="${escapeText((item.originalPricePaise/100).toFixed(2))}">Edit Details</button><button data-action="edit-product-commission" data-id="${escapeText(item.id)}">Set commission</button><button class="secondary" data-action="edit-product-identifiers" data-id="${escapeText(item.id)}">Barcode / model</button><button class="secondary" data-action="edit-trust-info" data-id="${escapeText(item.id)}">Trust info</button><button class="secondary" data-action="set-gst-classification" data-id="${escapeText(item.id)}">Set GST / HSN</button><button class="${item.outsideNeemuchDeliveryEnabled===true?'secondary':'success'}" data-action="toggle-outside-delivery" data-id="${escapeText(item.id)}">${item.outsideNeemuchDeliveryEnabled===true?'Disable Outside Delivery':'Enable Outside Delivery'}</button><button class="danger" data-action="remove-shop-product" data-id="${escapeText(item.id)}" data-name="${escapeText(item.name)}">Remove</button>${productTransitions(item.status).map(status=>`<button class="${status==='REJECTED'?'danger':'success'}" data-action="shop-product" data-id="${escapeText(item.id)}" data-value="${status}">${escapeText(status==='APPROVED'&&item.status==='PUBLISHED'?'UNPUBLISH':status.replaceAll('_',' '))}</button>`).join('')}</div></article>`).join('')||'<p>No products match the current search and filters.</p>'}</div>${paginationNav}`;
  byId('content').querySelectorAll('.card').forEach(card=>{const id=card.querySelector('[data-action="edit-shop-product"]')?.dataset.id;const item=filtered.find(product=>product.id===id);const heading=card.querySelector('h3');if(item?.exchangeAvailable===true)heading?.insertAdjacentHTML('afterend','<p><strong>Size exchange enabled</strong> | Rs 50 fee</p>');if(item?.outsideNeemuchDeliveryEnabled===true)heading?.insertAdjacentHTML('afterend','<p><strong>Outside Neemuch delivery requests enabled</strong></p>');});
}
function renderShopProductRequests(items){
  const all=Array.isArray(items)?items:[]; const f=adminFilters['shop-product-requests'];
  const filtered=all.filter(item=>matchesAdminSearch(item,['productName','productId','shopName','applicationId','action','status'])&&(f.status==='all'||item.status===f.status)&&(f.action==='all'||item.action===f.action));
  const controls=[adminSelect('Status','status',all.map(item=>item.status),f.status),adminSelect('Request type','action',all.map(item=>item.action),f.action)];
  byId('content').innerHTML=`<h2>Product change requests</h2>${adminFilterBar('Product change request filters',controls,filtered.length,all.length)}<div class="grid">${filtered.map(item=>{const changes=Array.isArray(item.changeSummary)?item.changeSummary:[];const summary=changes.length?`<table class="change-summary"><thead><tr><th>Changed field</th><th>Current value</th><th>Requested value</th></tr></thead><tbody>${changes.map(change=>`<tr><td><strong>${escapeText(change.field)}</strong></td><td>${escapeText(change.before)}</td><td>${escapeText(change.after)}</td></tr>`).join('')}</tbody></table>`:'<p class="muted">Seller requested this product be unpublished, or this legacy request has no saved field-by-field summary.</p>';return `<article class="card"><h3>${escapeText(item.productName||item.productId)}</h3><p>${escapeText(item.shopName||item.applicationId)} / ${escapeText(item.action)}</p>${summary}${item.rejectionReason?`<p class="error">${escapeText(item.rejectionReason)}</p>`:''}<strong>${escapeText(item.status)}</strong><div class="actions">${productRequestTransitions(item.status).map(status=>`<button class="${status==='REJECTED'?'danger':'success'}" data-action="shop-product-request" data-id="${escapeText(item.id)}" data-value="${status}">${escapeText(status.replaceAll('_',' '))}</button>`).join('')}</div></article>`;}).join('')||'<p>No product change requests match the current search and filters.</p>'}</div>`;
}
function storeReviewActions(item){
  const actions={pending:[['approved','Approve','success'],['rejected','Reject','danger']],approved:[['hidden','Hide','secondary']],rejected:[['approved','Approve','success']],hidden:[['approved','Approve','success']]}[item.status]||[];
  return actions.map(([value,label,style])=>`<button class="${style}" data-action="store-review" data-id="${escapeText(item.id)}" data-value="${value}">${label}</button>`).join('');
}
function renderProductReviews(items){
  const all=Array.isArray(items)?items:[];
  const filtered=all.filter(item=>matchesAdminSearch(item,
    ['productId','customerName','customerEmail','title','comment','status','id']));
  byId('content').innerHTML="<h2>Product reviews</h2><p class='muted'>Submissions and photos remain private until approved. Unverified reviews are clearly labeled.</p><div class='grid'>"+
    (filtered.map(item=>`<article class="card">
      <div class="order-heading"><div><h3>Product: ${escapeText(item.productId)}</h3>
        <small>${escapeText(item.id)}</small></div>${statusBadge(item.status)}</div>
      <p><strong>${escapeText(item.rating)} / 5 stars</strong> ${item.title?escapeText(item.title):''}</p>
      <p>${escapeText(item.comment)}</p>
      ${item.hasPhoto?`<img src="/api/admin/review-photo/${encodeURIComponent(item.id)}" alt="Submitted review photo" loading="lazy" style="width:160px;height:160px;object-fit:contain;border-radius:12px">`:''}
      <p class="muted">Customer: ${escapeText(item.customerName)} — ${escapeText(item.customerEmail)}</p>
      <p class="muted">${item.verifiedPurchase?'Verified purchase':'No purchase verified'} · ${istTime(item.updatedAt||item.createdAt)}</p>
      <div class="actions">${storeReviewActions(item).replaceAll('data-action="store-review"','data-action="product-review"')}</div>
    </article>`).join('')||'<p>No matching product reviews.</p>')+'</div>';
}
function renderStoreReviews(items){
  const all=Array.isArray(items)?items:[];
  const filtered=all.filter(item=>matchesAdminSearch(item,['storeName','customerName','customerEmail','title','comment','status','id']));
  byId('content').innerHTML=`<h2>Store reviews</h2><p class="muted">All new reviews stay private until approved. Customer details are shown only in this private administrator view.</p><div class="grid">${filtered.map(item=>`<article class="card"><div class="order-heading"><div><h3>${escapeText(item.storeName||item.storeId)}</h3><small>${escapeText(item.id)}</small></div>${statusBadge(item.status)}</div><p><strong>${escapeText(item.rating)} / 5 stars</strong>${item.title?` — ${escapeText(item.title)}`:''}</p><p>${escapeText(item.comment)}</p>${item.hasPhoto?`<img src="/api/admin/review-photo/${encodeURIComponent(item.id)}" alt="Review photo" loading="lazy" style="width:160px;height:160px;object-fit:contain;border-radius:12px">`:""}<p class="muted">Customer: ${escapeText(item.customerName)} · ${escapeText(item.customerEmail)}</p><p class="muted">Updated: ${istTime(item.updatedAt||item.createdAt)}</p><div class="actions">${storeReviewActions(item)}</div></article>`).join('')||'<p>No store reviews match the current search.</p>'}</div>`;
}
let trustGapFilter={gap:'any',category:'',q:'',page:1};
const TRUST_GAP_LABELS={noWarranty:'no warranty information',thinDescription:'thin description',noBoxContents:'no box contents',fewPhotos:'fewer than 3 photos'};
function renderTrustGaps(data){
  const f=trustGapFilter;
  const opt=(value,label,current)=>`<option value="${escapeText(value)}"${value===current?' selected':''}>${escapeText(label)}</option>`;
  const pages=Math.max(1,Math.ceil(data.matching/data.pageSize));
  byId('content').innerHTML=`<h2>Missing trust information</h2>
<p class="muted">Published products that lack information customers look for. Counts are for the shop and category filter below (${escapeText(data.total)} products). “Thin” means fewer than ${escapeText(data.thinDescriptionWords)} words. Clothing and similar items often have no warranty: leave them blank rather than inventing one.</p>
<div class="actions">${Object.entries(TRUST_GAP_LABELS).map(([key,label])=>`<span class="muted"><strong>${escapeText(data.counts[key])}</strong> ${escapeText(label)}</span>`).join(' · ')}</div>
<section class="order-filters" aria-label="Missing information filters"><label>Show<select data-trust-filter="gap">${opt('any','Any gap',f.gap)}${Object.entries(TRUST_GAP_LABELS).map(([key,label])=>opt(key,label,f.gap)).join('')}</select></label><label>Category<select data-trust-filter="category">${opt('','All categories',f.category)}${data.categories.map(name=>opt(name,name,f.category)).join('')}</select></label><label>Search product or shop<input data-trust-filter="q" value="${escapeText(f.q)}" maxlength="80"></label><div class="order-filter-summary"><span>${escapeText(data.matching)} match; page ${escapeText(data.page)} of ${escapeText(pages)}</span></div></section>
<div class="grid">${data.products.map(item=>`<article class="card"><h3>${escapeText(item.name)}</h3><small>${escapeText(item.shopName)} · ${escapeText(item.category)}</small><p>${item.missing.map(key=>`<strong>${escapeText(TRUST_GAP_LABELS[key]||key)}</strong>`).join(' · ')}</p><p class="muted">${escapeText(item.descriptionWords)} words in the description · ${escapeText(item.photos)} photo${item.photos===1?'':'s'}</p><div class="actions"><button data-action="edit-trust-info" data-id="${escapeText(item.id)}">Add trust info</button></div></article>`).join('')||'<p>No products match.</p>'}</div>
<div class="actions"><button class="secondary" data-action="trust-gaps-page" data-page="${data.page-1}"${data.page<=1?' disabled':''}>Previous</button><button class="secondary" data-action="trust-gaps-page" data-page="${data.page+1}"${data.page>=pages?' disabled':''}>Next</button></div>`;
  for(const control of byId('content').querySelectorAll('[data-trust-filter]')){
    control.addEventListener('change',async()=>{trustGapFilter={...trustGapFilter,[control.dataset.trustFilter]:control.value,page:1};await loadTab('trust-gaps');});
  }
}
async function editProductTrustInfo(productId){
  const data=await api(`/api/admin/shop-products/${encodeURIComponent(productId)}/trust-info`);
  const info=data.info,product=data.product;
  const yesNo=[{value:'no',label:'Not confirmed (hidden)'},{value:'yes',label:'Yes (shown to customers)'}];
  const fields=[
    {type:'note',lines:['Fill in only what you have checked yourself. Leave a field blank if you are not sure: blank fields are never shown and nothing is guessed.']},
    {name:'warrantyPeriod',label:'Warranty period',type:'text',value:info.warrantyPeriod,maxLength:40,help:'For example: 1 year. Shown as “1 year brand warranty” on the product page.'},
    {name:'warrantyType',label:'Warranty type',type:'select',value:info.warrantyType,options:[{value:'',label:'Not stated'},{value:'brand',label:'Brand warranty'},{value:'seller',label:'Seller warranty'},{value:'other',label:'Other'}]},
    {name:'boxContents',label:'What is in the box',type:'textarea',value:info.boxContents,maxLength:500,help:'One item per line.'},
    {name:'originalityConfirmed',label:'Original product confirmed',type:'select',value:info.originalityConfirmed?'yes':'no',options:yesNo,help:'Yes only after you have checked the item is genuine. Customers then see “Original [Brand] product”.'},
    {name:'gstBillAvailable',label:'GST bill available',type:'select',value:info.gstBillAvailable?'yes':'no',options:yesNo,help:'Yes only if a GST bill can really be given for this item.'},
  ];
  if(product.isWatch){
    fields.push(
      {name:'caseSize',label:'Case size',type:'text',value:info.caseSize,maxLength:40,help:'For example: 43 mm.'},
      {name:'strapMaterial',label:'Strap material',type:'text',value:info.strapMaterial,maxLength:60},
      {name:'waterResistance',label:'Water resistance',type:'text',value:info.waterResistance,maxLength:60,help:'As printed on the watch or box.'},
      {name:'movement',label:'Movement',type:'text',value:info.movement,maxLength:60,help:'For example: Quartz.'},
    );
  }
  if(product.images.length)fields.push({type:'photoLabels',label:'Photo labels',images:product.images,labels:data.photoLabels,value:info.photoLabels,help:'Label the photos that show the box, the tag or the warranty card. Customers see a small label on them.'});
  const values=await formDialog('Trust information: '+product.name,fields,'Save');if(!values)return false;
  const labels={};
  product.images.forEach((url,index)=>{if(values['photoLabel'+index])labels[url]=values['photoLabel'+index];});
  await api(`/api/admin/shop-products/${encodeURIComponent(productId)}/trust-info`,{method:'PATCH',body:JSON.stringify({
    warrantyPeriod:(values.warrantyPeriod||'').trim(),warrantyType:values.warrantyType||'',boxContents:(values.boxContents||'').trim(),
    originalityConfirmed:values.originalityConfirmed==='yes',gstBillAvailable:values.gstBillAvailable==='yes',
    caseSize:(values.caseSize||'').trim(),strapMaterial:(values.strapMaterial||'').trim(),waterResistance:(values.waterResistance||'').trim(),movement:(values.movement||'').trim(),
    photoLabels:labels})});
  status('Trust information saved for '+product.name+'.');
  return true;
}
let currentDealers=[];
const SELLER_GAP_LABELS={name:'shop name',address:'address',city:'city',pincode:'pincode',contact:'phone or email'};
function renderDealers(data){
  currentDealers=Array.isArray(data.dealers)?data.dealers:[];
  const sellers=Array.isArray(data.sellers)?data.sellers:[];
  const rows=currentDealers.map((item,index)=>({item,index})).filter(({item})=>matchesAdminSearch(item,['shopName','brand']));
  const gaps=sellers.filter(seller=>seller.missing.length);
  byId('content').innerHTML=`<h2>Authorised Dealer</h2>
<p class="muted">Customers see “Sourced from an authorised [Brand] dealer” on a product only when a row below is switched ON. Every row is OFF until you turn it on. Turn it on only when this shop is your approved supplier for that brand and every order for that brand is filled by this shop. The proof / reference stays private and is never shown to customers.</p>
<div class="grid">${rows.map(({item,index})=>`<article class="card"><h3>${escapeText(item.brand)}</h3><p>${escapeText(item.shopName)} · ${escapeText(item.products)} published product${item.products===1?'':'s'}</p>${item.brandIsShopName?'<p class="muted">This brand is the same as the shop name, so it is probably not a real brand.</p>':''}<p><strong>${item.enabled?'ON: shown to customers':'OFF'}</strong>${item.enabled?' · supplier fixed':''}</p>${item.proofReference?`<p class="muted">Private reference: ${escapeText(item.proofReference)}</p>`:''}<div class="actions"><button class="${item.enabled?'secondary':'success'}" data-action="edit-dealer" data-index="${index}">${item.enabled?'Change or turn off':'Set up'}</button></div></article>`).join('')||'<p>No shop and brand match the current search.</p>'}</div>
<h2>Seller details shown to customers</h2>
<p class="muted">The “Seller details” link on a product page opens the shop name, address and contact. It shows only when all of these are on file; nothing is guessed. ${sellers.length-gaps.length} of ${sellers.length} active shops are complete${data.sellerLinkEnabled===false?' (the link is switched OFF on the server)':''}.</p>
${gaps.length?`<ul>${gaps.map(seller=>`<li><strong>${escapeText(seller.shopName)}</strong>: missing ${seller.missing.map(key=>escapeText(SELLER_GAP_LABELS[key]||key)).join(', ')}</li>`).join('')}</ul>`:'<p>Every active shop is complete.</p>'}`;
}
async function editAuthorisedDealer(button){
  const item=currentDealers[Number(button.dataset.index)];
  if(!item)throw new Error('Row not found. Refresh and try again.');
  const values=await formDialog(`Authorised dealer: ${item.brand} from ${item.shopName}`,[
    {type:'note',lines:['Customers will read: “Sourced from an authorised '+item.brand+' dealer”. It never says Vibe4You itself is the dealer.']},
    {name:'enabled',label:'Show this line to customers',type:'select',value:item.enabled?'yes':'no',options:[{value:'no',label:'No (hidden)'},{value:'yes',label:'Yes (show)'}]},
    {name:'fixed',label:'The supplier is fixed for this brand',type:'select',value:item.supplierFixed?'yes':'no',options:[{value:'no',label:'No, the supplier may change (line stays hidden)'},{value:'yes',label:'Yes, every order for this brand comes from this shop'}],help:'If the supplier may change, leave this on No.'},
    {name:'proof',label:'Private proof / reference',type:'textarea',value:item.proofReference||'',maxLength:500,help:'For example: dealer letter or invoice number and where it is kept. Not shown to customers.'},
  ],'Save');if(!values)return false;
  await api('/api/admin/authorised-dealers',{method:'PATCH',body:JSON.stringify({applicationId:item.applicationId,brand:item.brand,enabled:values.enabled==='yes',supplierFixed:values.fixed==='yes',proofReference:(values.proof||'').trim()})});
  status(`Saved: ${item.brand} from ${item.shopName} is ${values.enabled==='yes'?'ON':'OFF'}.`);
  return true;
}
function renderInventory(items,shops=inventoryShops){
  const all=Array.isArray(items)?items:[]; const f=adminFilters.inventory;
  const stockMatch=item=>{const stock=Number(item.stock);return f.stock==='all'||(f.stock==='attention'&&stock<=5)||(f.stock==='out'&&stock===0)||(f.stock==='low'&&stock>0&&stock<=5)||(f.stock==='healthy'&&stock>5);};
  const knownShops=Array.isArray(shops)?shops:[];
  if(f.shop!=='all'&&!knownShops.some(shop=>shop.id===f.shop))f.shop='all';
  const shopOptions=['<option value="all"'+(f.shop==='all'?' selected':'')+'>All Shops</option>',...knownShops.map(shop=>`<option value="${escapeText(shop.id)}"${f.shop===shop.id?' selected':''}>${escapeText(shop.name)}${shop.status==='ACTIVE'?'':` (${escapeText(shop.status)})`}</option>`)].join('');
  const filtered=all.filter(item=>matchesAdminSearch(item,['productName','size','colour','variantId','productId','brand','category','department','storeName'])&&stockMatch(item)&&(f.category==='all'||item.category===f.category)&&(f.department==='all'||item.department===f.department)&&(f.shop==='all'||item.storeId===f.shop)&&(f.brand==='all'||item.brand===f.brand));
  const controls=[
    `<label>Stock<select data-admin-filter="stock"><option value="attention"${f.stock==='attention'?' selected':''}>Needs attention (5 or fewer)</option><option value="out"${f.stock==='out'?' selected':''}>Out of stock</option><option value="low"${f.stock==='low'?' selected':''}>Low stock (1-5)</option><option value="healthy"${f.stock==='healthy'?' selected':''}>Healthy stock (6+)</option><option value="all"${f.stock==='all'?' selected':''}>All stock</option></select></label>`,
    adminSelect('Category','category',all.map(item=>item.category),f.category),adminSelect('Department','department',all.map(item=>item.department),f.department),`<label>Shop<select data-admin-filter="shop">${shopOptions}</select></label>`,adminSelect('Brand','brand',all.map(item=>item.brand),f.brand),
  ];
  byId('content').innerHTML=`<h2>Inventory</h2>${adminFilterBar('Inventory filters',controls,filtered.length,all.length)}<table><thead><tr><th>Product</th><th>Shop / category</th><th>Variant</th><th>Stock</th><th>Action</th></tr></thead><tbody>${filtered.map(item=>{const variant=[item.size&&item.size!==DEFAULT_VARIANT_SIZE?item.size:'',item.colour&&item.colour!==DEFAULT_VARIANT_COLOUR?item.colour:''].filter(Boolean).join(' / ')||'Single stock';return `<tr><td><div class="inventory-product-cell">${inventoryThumbnail(item)}<span><strong>${escapeText(item.productName)}</strong><br><small>${escapeText(item.brand||'-')}</small></span></div></td><td>${escapeText(item.storeName||'-')}<br><small>${escapeText([item.category,item.department].filter(Boolean).join(' / '))}</small></td><td>${escapeText(variant)}<br><small>${escapeText(item.variantId)}</small></td><td><strong>${escapeText(item.stock)}</strong></td><td><button data-action="inventory" data-id="${escapeText(item.variantId)}">Adjust</button></td></tr>`;}).join('')}</tbody></table>${filtered.length?'':'<p>No inventory matches the current search and filters.</p>'}`;
}
function renderCustomers(items,pagination={}){
  const all=Array.isArray(items)?items:[];
  const f=adminFilters.customers;
  const total=Number(pagination.total||0);
  const page=Math.max(1,Number(pagination.page||1));
  const pageSize=Number(pagination.pageSize||50);
  const totalPages=Math.max(1,Number(pagination.totalPages||1));
  const first=total?(page-1)*pageSize+1:0;
  const last=total?first+all.length-1:0;
  const controls=[
    `<label>Status<select data-admin-filter="status"><option value="all"${f.status==='all'?' selected':''}>All</option><option value="active"${f.status==='active'?' selected':''}>Active</option><option value="disabled"${f.status==='disabled'?' selected':''}>Disabled</option></select></label>`,
    `<label>Per page<select data-customer-page-size><option value="25"${pageSize===25?' selected':''}>25</option><option value="50"${pageSize===50?' selected':''}>50</option><option value="100"${pageSize===100?' selected':''}>100</option></select></label>`
  ];
  const navigation=`<nav class="actions" aria-label="Customer pages"><span>Showing ${first}–${last} of ${total} customers · Page ${page} of ${totalPages}</span><button class="secondary" data-action="customer-page" data-page="${page-1}"${page<=1?' disabled':''}>Previous</button><button class="secondary" data-action="customer-page" data-page="${page+1}"${page>=totalPages?' disabled':''}>Next</button></nav>`;
  byId('content').innerHTML=`<h2>Customers</h2><div class="actions"><button class="success" data-action="create-owner">Create Store Owner Account</button></div><section class="order-filters" aria-label="Customer filters">${controls.join('')}<div class="order-filter-summary"><span><strong>${total}</strong> matching customers</span></div></section>${navigation}<table><thead><tr><th>Customer</th><th>Contact</th><th>Status</th><th>Action</th></tr></thead><tbody>${all.map(item=>`<tr><td>${escapeText(item.name)}<br><small>${escapeText(item.id)}</small></td><td>${escapeText(item.email||'')}<br>${escapeText(item.phone||'')}</td><td>${item.is_active?'Active':'Disabled'}</td><td><div class="actions">${whatsAppContact(item.phone)}<button data-action="reset-customer-password" data-id="${escapeText(item.id)}">Reset Password</button><button class="${item.is_active?'danger':'success'}" data-action="customer" data-id="${escapeText(item.id)}" data-value="${item.is_active?'false':'true'}">${item.is_active?'Disable':'Enable'}</button></div></td></tr>`).join('')}</tbody></table>${all.length?'':'<p>No customers match the current search and filters.</p>'}${navigation}`;
}

// Opens the product on the shop website, so an unfamiliar product or model name can be recognised at a glance.
function deliveryProductUrl(request){const slug=typeof request.productSlug==='string'?request.productSlug.trim():'';if(!slug||slug==='.'||slug==='..')return '';try{return `https://vibe4you.in/product/${encodeURIComponent(slug)}`;}catch{return '';}}
function addDeliveryProductLink(card,request){
  const url=deliveryProductUrl(request),name=card.querySelector(':scope > p > strong');
  if(!url||!name)return;
  const open=(text,label)=>{const link=document.createElement('a');link.href=url;link.target='_blank';link.rel='noopener noreferrer';link.textContent=text;link.setAttribute('aria-label',label);return link;};
  const productName=name.textContent;
  name.replaceChildren(open(productName,`${productName} (opens the product page in a new tab)`));
  const button=open('View Product ↗',`View product ${productName} for ${request.id}`);button.className='delivery-product-link';
  button.style.cssText='display:inline-flex;align-items:center;min-height:44px;padding:0 16px;border-radius:10px;background:#176c38;color:#fff;font-weight:700;text-decoration:none';
  const line=document.createElement('p');line.appendChild(button);name.parentElement.after(line);
}
function renderOutsideDeliveryRequests(items){
  const all=Array.isArray(items)?items:[];window.__outsideDeliveryRequests=all;const f=adminFilters['outside-delivery'];
  const needsFollowup=item=>['requested','quoted','payment_pending'].includes(item.status);
  const overdue=item=>needsFollowup(item)&&Number.isFinite(new Date(item.createdAt).getTime())&&Date.now()-new Date(item.createdAt).getTime()>7*24*60*60*1000;
  const filtered=all.filter(item=>{const address=item.address||{};const enriched={...item,destination:[address.name,address.phone,address.street,address.city,address.state,address.pincode].filter(Boolean).join(' ')};return matchesAdminSearch(enriched,['id','productName','storeName','status','destination','orderId'])&&(f.status==='all'||item.status===f.status)&&(!outsideFollowupOnly||overdue(item));});
  const pageSize=25,totalPages=Math.max(1,Math.ceil(filtered.length/pageSize));outsideDeliveryPage=Math.min(Math.max(1,outsideDeliveryPage),totalPages);
  const visible=filtered.slice((outsideDeliveryPage-1)*pageSize,outsideDeliveryPage*pageSize);
  const controls=[adminSelect('Status','status',all.map(item=>item.status),f.status)];
  const cards=visible.map(item=>{const address=item.address||{},quote=item.quote||{};const canQuote=['requested','quoted'].includes(item.status);const canReject=['requested','quoted'].includes(item.status);const quoteBlock=item.quote?`<div class="facts"><div class="fact"><small>Product subtotal</small><strong>Rs ${escapeText(quote.productSubtotal)}</strong></div><div class="fact"><small>Prepaid delivery</small><strong>Rs ${escapeText(quote.deliveryFee)}</strong></div><div class="fact"><small>Prepaid total</small><strong>Rs ${escapeText(quote.grandTotal)}</strong></div>${Number.isInteger(quote.codDeliveryFee)?`<div class="fact"><small>COD delivery</small><strong>Rs ${escapeText(quote.codDeliveryFee)}</strong></div><div class="fact"><small>COD total due at delivery</small><strong>Rs ${escapeText(quote.codGrandTotal)}</strong></div>`:""}<div class="fact"><small>${quote.codEstimatedDelivery?'Prepaid delivery estimate':'Delivery estimate'}</small><strong>${escapeText(quote.estimatedDelivery||'Not specified')}</strong></div>${quote.codEstimatedDelivery?`<div class="fact"><small>COD delivery estimate</small><strong>${escapeText(quote.codEstimatedDelivery)}</strong></div>`:''}</div>${quote.note?`<p class="muted"><strong>Customer message:</strong> ${escapeText(quote.note)}</p>`:''}`:`<p class="muted">Product subtotal: Rs ${escapeText(item.productSubtotal)}. Enter the courier/delivery charge before the customer can pay.</p>`;const actions=[canQuote?`<button class="success" data-action="outside-delivery-quote" data-id="${escapeText(item.id)}">${item.status==='quoted'?'Update Quote':'Quote Delivery & Send Payment Request'}</button>`:'',canReject?`<button class="danger" data-action="outside-delivery-reject" data-id="${escapeText(item.id)}">Reject</button>`:''].join('');return `<article class="card"><div class="order-heading"><div><small>Delivery request</small><h3>${escapeText(item.id)}</h3><span class="muted">${istTime(item.createdAt)}</span></div><div class="order-heading-status">${statusBadge(item.status)}${item.quote?`<strong>Rs ${escapeText(item.quote.grandTotal)}</strong>`:''}</div></div><p><strong>${escapeText(item.productName)}</strong> · ${escapeText(item.size||'')} ${item.colourName?`· ${escapeText(item.colourName)}`:''} · Qty ${escapeText(item.quantity)}</p><p class="muted">Store: ${escapeText(item.storeName||item.storeId||'-')}</p><div class="order-customer"><div><small>Customer</small><strong>${escapeText(address.name||'-')}</strong><span>${escapeText(address.phone||'-')}</span>${address.alternatePhone?`<span>Alt: ${escapeText(address.alternatePhone)}</span>`:''}${whatsAppContact(address.phone)}</div><div><small>Outside delivery address</small><strong>${escapeText(address.street||'-')}</strong><span>${escapeText([address.city,address.state,address.pincode].filter(Boolean).join(', '))}</span></div><div><small>Linked order</small><strong>${escapeText(item.orderId||'Not paid yet')}</strong><span>${item.paidAt?`Paid ${istTime(item.paidAt)}`:'Waiting for payment / quote'}</span></div></div>${quoteBlock}${item.rejectionReason?`<p class="error"><strong>Rejected:</strong> ${escapeText(item.rejectionReason)}</p>`:''}${actions?`<div class="actions">${actions}</div>`:''}</article>`;}).join('');
  byId('content').innerHTML=`<h2>Outside Neemuch delivery requests</h2><p class="muted">Only products whose shop owner opted in appear here. Quote Prepaid Rs 100 and COD Rs 150, or enter custom Prepaid and COD delivery charges separately. You can give each a different delivery time. The customer chooses how to pay.</p>${adminFilterBar('Outside delivery request filters',controls,filtered.length,all.length)}<div class="grid">${cards||'<p>No outside-Neemuch delivery requests match the current search and filters.</p>'}</div>`;
  const overview=document.createElement('p');overview.className='muted';
  overview.textContent=`${all.filter(needsFollowup).length} requests need action · ${all.filter(overdue).length} older than 7 days`;
  const followup=document.createElement('button');followup.className='secondary';followup.dataset.action='outside-delivery-followup';followup.textContent=outsideFollowupOnly?'Show All Requests':'Show Overdue Follow-ups';
  byId('content').querySelector('h2').after(overview,followup);
  const manageTeam=document.createElement('button');manageTeam.type='button';manageTeam.className='secondary';manageTeam.textContent='Manage Team Names';
  manageTeam.disabled=!deliveryTeam;manageTeam.addEventListener('click',()=>editDeliveryTeam(manageTeam));followup.after(manageTeam);
  if(!deliveryTeam){const warning=document.createElement('p');warning.className='error';warning.textContent='Team notes are unavailable right now. Delivery requests can still be handled.';manageTeam.after(warning);}
  const nav=document.createElement('nav');nav.className='actions';nav.setAttribute('aria-label','Outside delivery pages');
  const pageLabel=document.createElement('span');pageLabel.textContent=`Showing ${visible.length?((outsideDeliveryPage-1)*pageSize+1):0}–${(outsideDeliveryPage-1)*pageSize+visible.length} of ${filtered.length} · Page ${outsideDeliveryPage} of ${totalPages}`;
  nav.appendChild(pageLabel);
  for(const [label,page] of [['Previous',outsideDeliveryPage-1],['Next',outsideDeliveryPage+1]]){const button=document.createElement('button');button.className='secondary';button.dataset.action='outside-delivery-page';button.dataset.page=String(page);button.textContent=label;button.disabled=page<1||page>totalPages;nav.appendChild(button);}
  byId('content').querySelector('.grid').before(nav);
  byId('content').querySelectorAll('.grid > .card').forEach((card,index)=>{
    const request=visible[index];
    if(!request)return;
    const team=deliveryNotesSections(request);
    if(team){card.querySelector('.order-heading').after(team.attendance);}
    addDeliveryProductLink(card,request);
    let actions=card.querySelector('.actions');
    if(!actions){actions=document.createElement('div');actions.className='actions';card.appendChild(actions);}
    const linkedOrder=request.linkedOrder;
    if(linkedOrder&&linkedOrder.status==='cancelled'){
      const closed=document.createElement('div');closed.className='order-cancellation delivery-order-cancelled';
      const title=document.createElement('strong');title.textContent=linkedOrder.paymentStatus==='refunded'?'Cancelled – refunded':'Linked order cancelled';
      const note=document.createElement('span');note.textContent='Do not arrange delivery. Open the linked order for details.';
      closed.append(title,note);card.querySelector('.order-heading').after(closed);
    }
    if(['quoted','payment_pending'].includes(request.status)&&request.quote){
      const button=document.createElement('button');button.className='success';button.dataset.action='outside-delivery-external-payment';button.dataset.id=request.id;button.textContent='Verify Direct QR / Bank Payment';actions.appendChild(button);
    }
    if(request.orderId&&linkedOrder&&SHIPPABLE_ORDER_STATUSES.includes(linkedOrder.status)&&linkedOrder.paymentStatus!=='refunded'){
      const button=document.createElement('button');button.className='secondary';button.dataset.action='edit-order';button.dataset.id=request.orderId;button.textContent='Edit';actions.appendChild(button);
    }
    if(request.orderId){
      const button=document.createElement('button');button.className='secondary';button.dataset.action='outside-delivery-linked-order';button.dataset.id=request.orderId;button.textContent='Open Linked Order';actions.appendChild(button);
    }
    if(team){card.appendChild(team.comments);}
  });
}
let deliveryTeam = null;
const deliveryCommentDrafts = new Map();
// saves still on their way: a card drawn again meanwhile must not allow the same comment to be sent twice
const deliveryCommentPending = new Set();
function deliveryCurrentNotes(requestId){return (window.__outsideDeliveryRequests||[]).find(item=>item.id===requestId)?.teamNotes||null;}
// the card on screen is not the one that started the save (page change or reload): draw the list again
function deliveryRedraw(node){if(!node.isConnected&&activeTab==='outside-delivery')renderOutsideDeliveryRequests(window.__outsideDeliveryRequests||[]);}
function deliveryNoteTime(value){const date=new Date(value);return Number.isFinite(date.getTime())?date.toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'numeric',month:'short',year:'numeric',hour:'numeric',minute:'2-digit'}):'';}
function deliveryText(tag,text,className){const node=document.createElement(tag);node.textContent=text;if(className)node.className=className;return node;}
function deliveryNotesSections(request){
  const notes=request.teamNotes;
  if(!deliveryTeam||!notes)return null;
  const attendance=document.createElement('section');attendance.className='delivery-attendance';attendance.setAttribute('aria-label',`Attendance for ${request.id}`);
  const section=document.createElement('section');section.className='delivery-notes';section.setAttribute('aria-label',`Comments on ${request.id}`);
  const requestPath=`/api/admin/outside-delivery-requests/${encodeURIComponent(request.id)}`;

  const attendeeLabel=document.createElement('label');attendeeLabel.textContent='Who is attending';
  const select=document.createElement('select');select.dataset.deliveryAttendee=request.id;
  const names=notes.attendee&&!deliveryTeam.includes(notes.attendee)?[...deliveryTeam,notes.attendee]:deliveryTeam;
  select.appendChild(new Option('Not assigned',''));
  for(const name of names)select.appendChild(new Option(name,name));
  select.value=notes.attendee;
  attendeeLabel.appendChild(select);
  const attendeeInfo=deliveryText('small','','muted');
  const showAttendeeInfo=()=>{attendeeInfo.textContent=notes.attendee?`Set by ${notes.attendeeUpdatedBy} on ${deliveryNoteTime(notes.attendeeUpdatedAt)}`:(deliveryTeam.length?'':'Add names with "Manage Team Names" first.');};
  showAttendeeInfo();
  // errors also appear on the card itself: the page message at the top is off screen far down a long list
  const problemLine=()=>{const node=deliveryText('p','','error');node.setAttribute('role','alert');node.hidden=true;return node;};
  const showProblem=(node,message)=>{node.textContent=message;node.hidden=!message;error(message);};
  const attendeeProblem=problemLine();
  select.addEventListener('change',async()=>{
    select.disabled=true;showProblem(attendeeProblem,'');status('');
    try{
      const result=await api(`${requestPath}/attendee`,{method:'POST',body:JSON.stringify({attendee:select.value})});
      Object.assign(notes,result.attendance);showAttendeeInfo();
      const current=deliveryCurrentNotes(request.id);if(current&&current!==notes)Object.assign(current,result.attendance);
      status(notes.attendee?`${notes.attendee} is now attending ${request.id}.`:`Nobody is assigned to ${request.id}.`);
      deliveryRedraw(select);
    }catch(cause){select.value=notes.attendee;showProblem(attendeeProblem,cause.message);}
    finally{select.disabled=false;}
  });

  const list=document.createElement('div');
  const showComments=()=>{
    list.replaceChildren(...notes.comments.map(comment=>{
      const item=document.createElement('p');
      const body=deliveryText('span',comment.body);body.style.whiteSpace='pre-wrap';body.style.overflowWrap='anywhere';
      item.append(deliveryText('strong',comment.author),deliveryText('small',` · ${deliveryNoteTime(comment.createdAt)}`,'muted'),document.createElement('br'),body);
      return item;
    }));
    if(!notes.comments.length)list.appendChild(deliveryText('p','No comments yet.','muted'));
  };
  showComments();

  const commentLabel=document.createElement('label');commentLabel.textContent='New comment';
  const input=document.createElement('textarea');input.rows=2;input.maxLength=500;input.placeholder='Example: Called the customer, courier charge being checked';
  input.value=deliveryCommentDrafts.get(request.id)||'';
  input.addEventListener('input',()=>deliveryCommentDrafts.set(request.id,input.value));
  commentLabel.appendChild(input);
  const add=document.createElement('button');add.type='button';add.className='secondary';add.textContent='Add Comment';add.style.marginTop='10px';
  const commentProblem=problemLine();
  if(deliveryCommentPending.has(request.id)){add.disabled=true;input.readOnly=true;}
  add.addEventListener('click',async()=>{
    const text=input.value.trim();
    showProblem(commentProblem,'');status('');
    if(!text){showProblem(commentProblem,'Write a comment first.');input.focus();return;}
    if(deliveryCommentPending.has(request.id))return;
    deliveryCommentPending.add(request.id);add.disabled=true;input.readOnly=true;
    let failure='';
    try{
      const result=await api(`${requestPath}/comments`,{method:'POST',body:JSON.stringify({comment:text})});
      const current=deliveryCurrentNotes(request.id);
      for(const target of new Set([notes,current]))if(target&&!target.comments.some(item=>item.id===result.comment.id))target.comments.push(result.comment);
      showComments();input.value='';deliveryCommentDrafts.delete(request.id);
      status(`Comment added to ${request.id}.`);
    }catch(cause){failure=cause.message;showProblem(commentProblem,failure);}
    finally{deliveryCommentPending.delete(request.id);add.disabled=false;input.readOnly=false;deliveryRedraw(add);}
  });

  attendance.append(attendeeLabel,attendeeInfo,attendeeProblem);
  section.append(deliveryText('h4','Comments'),list,commentLabel,add,commentProblem);
  return {attendance,comments:section};
}
async function editDeliveryTeam(button){
  button.disabled=true;error('');status('');
  try{
    const savedNames=async()=>{const team=(await api('/api/admin/outside-delivery-requests')).team;if(!Array.isArray(team))throw new Error('Team notes are unavailable right now.');return team;};
    // start from the names saved now, not from when this page was opened
    let previous=await savedNames(),typed=previous.join('\n'),problem='';
    for(;;){
      const answer=formDialog('Team names for "Who is attending"',[
        {name:'names',label:'One name per line',type:'textarea',maxLength:1300,value:typed,help:'Up to 30 names. Removing a name does not change requests already assigned to it.'},
      ],'Save Names');
      byId('admin-dialog-error').textContent=problem;
      const values=await answer;
      if(!values){await loadTab('outside-delivery');return;}
      typed=String(values.names||'');
      const names=typed.split(/\r?\n/).map(name=>name.trim()).filter(Boolean);
      try{await api('/api/admin/delivery-team',{method:'POST',body:JSON.stringify({names,previous})});break;}
      catch(cause){
        // keep what was typed and say why; if someone else saved meanwhile, show their names
        problem=cause.message;
        const now=await savedNames();
        if(JSON.stringify(now)!==JSON.stringify(previous)){previous=now;problem=`${cause.message} Saved now: ${now.join(', ')||'no names'}.`;}
      }
    }
    await loadTab('outside-delivery');
    status('Team names saved.');
  }catch(cause){error(cause.message);}
  finally{button.disabled=false;}
}
const STORY_VIDEO_MAX_BYTES=8*1024*1024;
const STORY_MEDIA_ACCEPT='image/jpeg,image/png,image/webp,image/heic,image/heif,.heic,.heif,video/mp4,video/webm';
const STORY_PAGE_SIZE=24;
const STORY_PHOTO_MAX_WIDTH=1080,STORY_PHOTO_MAX_HEIGHT=1920,STORY_PHOTO_TARGET_BYTES=250*1024,STORY_POSTER_WIDTH=360;
const storyGrid={cursor:null,loading:false,playing:null,products:new Map()};
function storyIsVideo(file){return ['video/mp4','video/webm'].includes(String(file?.type||'').toLowerCase());}
// Story photos are phone-sized (about 1080 px wide at most): customers watch them full screen on a phone.
async function prepareStoryPhoto(file){
  validateAdminImageFile(file);
  let decoded;
  try{decoded=await decodeAdminImage(file);}catch{throw new Error(`Image ${file.name} could not be decoded. On iPhone, choose it from Photos or export it as JPEG.`);}
  try{
    const scale=Math.min(1,STORY_PHOTO_MAX_WIDTH/decoded.width,STORY_PHOTO_MAX_HEIGHT/decoded.height);
    const width=Math.max(1,Math.round(decoded.width*scale)),height=Math.max(1,Math.round(decoded.height*scale));
    const canvas=document.createElement('canvas');canvas.width=width;canvas.height=height;
    const context=canvas.getContext('2d');if(!context)throw new Error('Image compression failed.');
    context.drawImage(decoded.source,0,0,width,height);
    let smallest=null;
    for(const quality of [.8,.7,.6,.5,.4,.3]){
      const blob=await new Promise((resolve,reject)=>canvas.toBlob(result=>result?resolve(result):reject(new Error('Image compression failed.')),'image/webp',quality));
      if(!smallest||blob.size<smallest.size)smallest=blob;
      if(blob.size<=STORY_PHOTO_TARGET_BYTES)return blob;
    }
    if(smallest&&smallest.size<=ADMIN_IMAGE_MAX_BYTES)return smallest;
    throw new Error('Image is still too large after compression.');
  }finally{decoded?.close?.();}
}
// A small still of a video, made in the browser (the server cannot convert video). Resolves to a WebP blob.
function storyVideoPoster(url){
  return new Promise((resolve,reject)=>{
    const video=document.createElement('video');
    let finished=false;
    const finish=(error,blob)=>{if(finished)return;finished=true;clearTimeout(timer);try{video.pause();video.removeAttribute('src');video.load();}catch{}error?reject(error):resolve(blob);};
    const timer=setTimeout(()=>finish(new Error('The poster took too long.')),20000);
    video.muted=true;video.playsInline=true;video.preload='auto';
    video.addEventListener('error',()=>finish(new Error('The video could not be read.')));
    video.addEventListener('loadeddata',()=>{video.currentTime=Math.min(1,(video.duration||2)/2);});
    video.addEventListener('seeked',()=>{
      try{
        const sourceWidth=video.videoWidth||STORY_POSTER_WIDTH,sourceHeight=video.videoHeight||STORY_POSTER_WIDTH;
        const scale=Math.min(1,STORY_POSTER_WIDTH/sourceWidth);
        const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(sourceWidth*scale));canvas.height=Math.max(1,Math.round(sourceHeight*scale));
        canvas.getContext('2d').drawImage(video,0,0,canvas.width,canvas.height);
        canvas.toBlob(blob=>blob&&blob.type==='image/webp'?finish(null,blob):finish(new Error('This browser cannot make WebP posters. Use Chrome.')),'image/webp',.7);
      }catch(error){finish(error);}
    });
    video.src=url;
  });
}
function stopStoryVideo(){
  const playing=storyGrid.playing;if(!playing)return;
  storyGrid.playing=null;
  try{playing.video.pause();playing.video.removeAttribute('src');playing.video.load();}catch{}
  playing.frame.replaceChildren(...playing.restore);
}
// A video is loaded only when Play is pressed, and only one at a time.
function playStoryVideo(story,frame){
  stopStoryVideo();
  const restore=Array.from(frame.childNodes);
  const video=document.createElement('video');
  video.controls=true;video.muted=true;video.playsInline=true;video.preload='metadata';video.style.maxWidth='160px';video.style.maxHeight='220px';
  video.src=story.url;
  frame.replaceChildren(video);
  storyGrid.playing={video,frame,restore};
  const started=video.play();if(started&&typeof started.catch==='function')started.catch(()=>{});
}
function storyTile(story){
  const tile=document.createElement('div');tile.className='image-tile';tile.dataset.storyId=story.id;
  const frame=document.createElement('div');
  if(story.kind==='video'){
    if(story.poster){const image=document.createElement('img');image.src=story.poster;image.alt=story.caption||'Story video';image.loading='lazy';image.decoding='async';frame.appendChild(image);}
    else{const blank=document.createElement('div');blank.textContent='Video';Object.assign(blank.style,{width:'96px',height:'96px',display:'flex',alignItems:'center',justifyContent:'center',border:'1px solid #cfd2ca',borderRadius:'9px',background:'#eef0ea',fontSize:'12px',fontWeight:'700'});frame.appendChild(blank);}
    tile.appendChild(frame);
    const play=document.createElement('button');play.type='button';play.textContent='Play';play.addEventListener('click',()=>playStoryVideo(story,frame));tile.appendChild(play);
  }else{
    const image=document.createElement('img');image.src=story.url;image.alt=story.caption||'Story photo';image.loading='lazy';image.decoding='async';frame.appendChild(image);tile.appendChild(frame);
  }
  const product=story.productId?storyGrid.products.get(story.productId):null;
  if(story.productId){const tied=document.createElement('span');tied.textContent='Product: '+(product?.name||'no longer published');tile.appendChild(tied);}
  if(story.caption){const caption=document.createElement('span');caption.textContent=story.caption;tile.appendChild(caption);}
  const remove=document.createElement('button');remove.type='button';remove.className='danger';remove.dataset.action='remove-story';remove.dataset.id=story.id;remove.textContent='Remove';tile.appendChild(remove);
  return tile;
}
function appendStoryPage(data,tiles,more){
  for(const product of Array.isArray(data?.products)?data.products:[])storyGrid.products.set(product.id,product);
  for(const story of Array.isArray(data?.stories)?data.stories:[])tiles.appendChild(storyTile(story));
  storyGrid.cursor=typeof data?.nextCursor==='string'?data.nextCursor:null;
  more.hidden=!storyGrid.cursor;
}
function renderStories(data){
  stopStoryVideo();
  storyGrid.products=new Map();storyGrid.cursor=null;storyGrid.loading=false;
  const limit=Number(data?.limit)||0,count=Number(data?.universalCount)||0,full=limit>0&&count>=limit;
  const root=byId('content');
  root.innerHTML='<h2>Stories</h2>';
  const help=document.createElement('p');help.className='muted';
  help.textContent='Stories you add here are not tied to a product. Every customer sees all of them, newest first, when they tap the round story icon above the WhatsApp button. Only administrators can add or remove stories. Photos are optimised automatically (phone size); videos must be MP4 or WebM, up to 8 MB (about 15-30 seconds). Up to '+limit+' stories can be live at once.';
  root.appendChild(help);
  const actions=document.createElement('div');actions.className='actions';
  const add=document.createElement('button');add.className='success';add.dataset.action='add-story';add.textContent='Add Story';
  if(full){add.disabled=true;add.title='The limit of '+limit+' stories is reached. Remove one first.';}
  actions.appendChild(add);
  const posters=document.createElement('button');posters.type='button';posters.textContent='Create missing video posters';
  posters.title='Makes a small still for older videos so this page and the customer viewer can show them without loading the video. Safe to run again; the videos are not changed.';
  posters.addEventListener('click',async()=>{posters.disabled=true;try{await createMissingStoryPosters();}catch(error){status(error.message||'Posters could not be created.');}finally{posters.disabled=false;}});
  actions.appendChild(posters);
  root.appendChild(actions);
  if(full){const note=document.createElement('p');note.className='muted';note.textContent='The limit of '+limit+' stories is reached. Remove a story to add another.';root.appendChild(note);}
  if(!(data?.total>0)){const empty=document.createElement('p');empty.className='muted';empty.textContent='No stories yet. Choose Add Story to publish a photo or short video.';root.appendChild(empty);return;}
  const card=document.createElement('article');card.className='card';
  const heading=document.createElement('h3');heading.textContent='Stories shown to everyone ('+count+' of '+limit+'), newest first';card.appendChild(heading);
  const tiles=document.createElement('div');tiles.className='image-tiles';card.appendChild(tiles);
  const more=document.createElement('button');more.type='button';more.textContent='Show more stories';more.hidden=true;
  more.addEventListener('click',async()=>{
    if(storyGrid.loading||!storyGrid.cursor)return;
    storyGrid.loading=true;more.disabled=true;
    try{appendStoryPage(await api('/api/admin/product-stories?limit='+STORY_PAGE_SIZE+'&cursor='+encodeURIComponent(storyGrid.cursor)),tiles,more);}
    catch(error){status(error.message||'More stories could not be loaded.');}
    finally{storyGrid.loading=false;more.disabled=false;}
  });
  card.appendChild(more);root.appendChild(card);
  appendStoryPage(data,tiles,more);
}
async function createMissingStoryPosters(){
  const list=(await api('/api/admin/product-stories/missing-posters')).videos||[];
  if(!list.length){status('Every video already has a poster.');return;}
  let made=0,failed=0;
  for(const [index,item] of list.entries()){
    status(`Creating poster ${index+1} of ${list.length}...`);
    try{
      const blob=await storyVideoPoster(item.url);
      await api('/api/admin/product-stories/poster',{method:'POST',body:JSON.stringify({videoUrl:item.url,dataBase64:await blobBase64(blob)})});
      made+=1;
    }catch{failed+=1;}
  }
  status(`Posters created: ${made}. Could not create: ${failed}.`+(failed?' Run it again to retry.':''));
}
async function addProductStory(){
  const values=await formDialog('Add story',[
    {name:'media',label:'Photo or short video',type:'file',accept:STORY_MEDIA_ACCEPT,required:true,help:'Photo (JPG, PNG, WebP, HEIC) or video (MP4 or WebM, up to 8 MB). Portrait 9:16 looks best. Every customer can see it.'},
    {name:'caption',label:'Caption (optional)',type:'text',maxLength:120},
  ],'Publish story');
  if(!values)return false;
  const file=values.media;
  if(!(file instanceof File)||file.size<=0)throw new Error('Choose a photo or video.');
  let upload;
  if(storyIsVideo(file)){
    if(file.size>STORY_VIDEO_MAX_BYTES)throw new Error('This video is larger than 8 MB. Trim or compress it, then try again.');
    status(`Uploading ${file.name}...`);
    upload={fileName:file.name.slice(0,120),contentType:file.type.toLowerCase(),dataBase64:await blobBase64(file)};
    // a small still of the video, so the admin grid and the customer viewer need not load the video to show it; optional
    const objectUrl=URL.createObjectURL(file);
    try{upload.posterBase64=await blobBase64(await storyVideoPoster(objectUrl));}catch{}finally{URL.revokeObjectURL(objectUrl);}
  }else{
    status(`Optimising ${file.name}...`);
    upload=await adminImageUploadPayload(file,await prepareStoryPhoto(file));
  }
  await api('/api/admin/product-stories',{method:'POST',body:JSON.stringify({caption:String(values.caption||'').trim(),...upload})});
  status('Story published. Customers can now watch it under the story icon.');
  return true;
}
async function removeProductStory(storyId){
  const answer=await formDialog('Remove story',[{name:'confirmation',label:'Type REMOVE to take this story down. Customers will no longer see it.',required:true}],'Remove story');
  if(!answer)return false;
  if(String(answer.confirmation||'').trim().toUpperCase()!=='REMOVE')throw new Error('Type REMOVE to remove the story.');
  await api(`/api/admin/product-stories/${encodeURIComponent(storyId)}/remove`,{method:'POST',body:'{}'});
  status('Story removed.');
  return true;
}
function offerTime(seconds){return istDateTime(new Date(Number(seconds)*1000).toISOString());}
function offerPushText(push){
  if(!push||push.state==='none')return 'No notification sent';
  if(push.state==='sending')return 'Sending to '+push.target+' device(s)...';
  const extra=[];if(push.gone)extra.push(push.gone+' expired and removed');if(push.failed)extra.push(push.failed+' not delivered');
  return (push.state==='failed'?'Stopped early. ':'')+'Sent to '+push.sent+' of '+push.target+' device(s)'+(extra.length?' ('+extra.join(', ')+')':'');
}
function offerFact(label,value){const fact=document.createElement('div');fact.className='fact';const small=document.createElement('small');small.textContent=label;const strong=document.createElement('strong');strong.textContent=value;fact.append(small,strong);return fact;}
function renderOffers(data){
  const offers=Array.isArray(data?.offers)?data.offers:[];
  const root=byId('content');root.replaceChildren();
  const heading=document.createElement('h2');heading.textContent='Offer pop-up';root.appendChild(heading);
  const intro=document.createElement('p');intro.className='muted';
  intro.textContent='Write one short offer. Customers who have the website open see it as a pop-up with a short chime, once per device, within about a minute. It is never shown on the cart or checkout pages. You can also send a notification to customers who chose "Get offer alerts"; they hear their own phone or computer notification sound, even when the website is closed. A new offer replaces the one showing now. Up to 4 notifications can be sent in 24 hours.';
  root.appendChild(intro);
  const facts=document.createElement('div');facts.className='facts';
  facts.append(offerFact('Devices with offer alerts on',String(Number(data?.subscribers)||0)),offerFact('Notifications ready',data?.pushReady===true?'Yes':'No'));
  root.appendChild(facts);
  const actions=document.createElement('div');actions.className='actions';
  const add=document.createElement('button');add.className='success';add.dataset.action='add-offer';add.textContent='New offer';actions.appendChild(add);root.appendChild(actions);
  const showing=offers.find(offer=>offer.status==='showing');
  const card=document.createElement('section');card.className='card';
  if(showing){
    const title=document.createElement('h3');title.textContent='Showing now: '+showing.title;card.appendChild(title);
    const body=document.createElement('p');body.textContent=showing.body;card.appendChild(body);
    const detail=document.createElement('p');detail.className='muted';
    detail.textContent=(showing.link?'Opens '+showing.link+'. ':'No link. ')+(showing.sound?'Chime on. ':'Silent. ')+'Shown until '+offerTime(showing.endsAt)+'. '+offerPushText(showing.push)+'.';
    card.appendChild(detail);
    const stop=document.createElement('button');stop.className='danger';stop.dataset.action='stop-offer';stop.dataset.id=showing.id;stop.textContent='Stop showing';card.appendChild(stop);
  }else{
    const none=document.createElement('p');none.className='muted';none.textContent='No offer is showing. Customers see no pop-up.';card.appendChild(none);
  }
  root.appendChild(card);
  if(!offers.length)return;
  const table=document.createElement('table');
  const head=document.createElement('thead');const headRow=document.createElement('tr');
  for(const label of ['Created','Title','Status','Until','Notification']){const cell=document.createElement('th');cell.textContent=label;headRow.appendChild(cell);}
  head.appendChild(headRow);table.appendChild(head);
  const body=document.createElement('tbody');
  for(const offer of offers){
    const row=document.createElement('tr');
    for(const text of [offerTime(offer.createdAt),offer.title,offer.status==='showing'?'Showing':offer.status==='stopped'?'Stopped':'Ended',offerTime(offer.endsAt),offerPushText(offer.push)]){const cell=document.createElement('td');cell.textContent=text;row.appendChild(cell);}
    body.appendChild(row);
  }
  table.appendChild(body);root.appendChild(table);
}
async function publishOffer(){
  const info=await api('/api/admin/offers');
  const subscribers=Number(info.subscribers)||0;
  const durations=(Array.isArray(info.durations)?info.durations:[24]).map(hours=>({value:String(hours),label:hours<24?hours+(hours===1?' hour':' hours'):(hours/24)+(hours===24?' day':' days')}));
  const values=await formDialog('New offer',[
    {name:'title',label:'Title (shown in bold)',type:'text',required:true,maxLength:60},
    {name:'body',label:'Message',type:'textarea',required:true,maxLength:160,help:'One or two short lines, up to 160 characters.'},
    {name:'link',label:'Page to open (optional)',type:'text',maxLength:200,placeholder:'/products',help:'A page on vibe4you.in, for example /products. Leave empty for no button.'},
    {name:'hours',label:'Show for',type:'select',options:durations,value:'24'},
    {name:'sound',label:'Chime when the pop-up appears',type:'select',options:[{value:'yes',label:'Yes'},{value:'no',label:'No, silent'}],value:'yes'},
    {name:'sendPush',label:'Also send a notification',type:'select',options:[{value:'no',label:'No, pop-up only'},{value:'yes',label:'Yes, to '+subscribers+' device(s) that turned on offer alerts'}],value:'no',help:'A notification cannot be taken back once it is sent.'},
  ],'Publish offer');
  if(!values)return false;
  const sendPush=values.sendPush==='yes';
  if(sendPush){
    const answer=await formDialog('Send notification',[{name:'confirmation',label:'This sends a notification to '+subscribers+' device(s) right now and cannot be taken back. Type SEND to continue.',required:true}],'Send now');
    if(!answer)return false;
    if(String(answer.confirmation||'').trim().toUpperCase()!=='SEND')throw new Error('Type SEND to send the notification.');
  }
  const result=await api('/api/admin/offers',{method:'POST',body:JSON.stringify({
    title:String(values.title||'').trim(),body:String(values.body||'').trim(),link:String(values.link||'').trim(),
    hours:Number(values.hours),sound:values.sound==='yes',sendPush,
  })});
  status('Offer published. Customers will see it within about a minute.'+(sendPush?(result.pushProblem?' The notification was NOT sent: '+result.pushProblem.message:' The notification is being sent to '+subscribers+' device(s).'):''));
  return true;
}
function renderPaymentAlerts(items){
  const all=Array.isArray(items)?items:[]; const f=adminFilters['payment-alerts'];
  const filtered=all.filter(item=>matchesAdminSearch(item,['type','entityId','styleDashOrderId','razorpayPaymentId','status','recordedAt'])&&(f.status==='all'||item.status===f.status)&&(f.type==='all'||item.type===f.type));
  const controls=[adminSelect('Status','status',all.map(item=>item.status),f.status),adminSelect('Event','type',all.map(item=>item.type),f.type)];
  byId('content').innerHTML=`<h2>Payment alerts requiring attention</h2>${adminFilterBar('Payment alert filters',controls,filtered.length,all.length)}<table><thead><tr><th>Time</th><th>Event</th><th>Vibe4You order</th><th>Payment reference</th><th>Status</th></tr></thead><tbody>${filtered.map(item=>`<tr><td>${istTime(item.recordedAt)}</td><td><strong>${escapeText(item.type)}</strong><br><small>${escapeText(item.entityId)}</small></td><td>${escapeText(item.styleDashOrderId||'Unmatched')}</td><td>${escapeText(item.razorpayPaymentId)}</td><td>${escapeText(item.status)}</td></tr>`).join('')}</tbody></table>${filtered.length?'':'<p>No payment alerts match the current search and filters.</p>'}`;
}
function renderSystem(system){byId('content').innerHTML=`<h2>System</h2><div class="facts"><div class="fact"><small>Admin service</small><strong>${escapeText(system.adminService)}</strong></div><div class="fact"><small>Database</small><strong>${escapeText(system.database.database)}</strong><small>Migration ${escapeText(system.database.migrationVersion)}</small></div><div class="fact"><small>Public service</small><strong>${escapeText(system.publicService.status)}</strong></div><div class="fact"><small>Payment mode</small><strong>${escapeText(system.paymentMode)}</strong></div><div class="fact"><small>Latest backup</small><strong>${escapeText(system.latestBackup||'None')}</strong></div></div>`;}
function renderAudit(items){
  const all=Array.isArray(items)?items:[]; const f=adminFilters.audit;
  const filtered=all.filter(item=>matchesAdminSearch(item,['created_at','action','target_type','target_id','result'])&&(f.result==='all'||item.result===f.result)&&(f.target==='all'||item.target_type===f.target)&&(f.action==='all'||item.action===f.action));
  const controls=[adminSelect('Result','result',all.map(item=>item.result),f.result),adminSelect('Target','target',all.map(item=>item.target_type),f.target),adminSelect('Action','action',all.map(item=>item.action),f.action)];
  byId('content').innerHTML=`<h2>Administrator audit</h2>${adminFilterBar('Audit filters',controls,filtered.length,all.length)}<table><thead><tr><th>Time</th><th>Action</th><th>Target</th><th>Result</th></tr></thead><tbody>${filtered.map(item=>`<tr><td>${istTime(item.created_at)}</td><td>${escapeText(item.action)}</td><td>${escapeText(item.target_type)} ${escapeText(item.target_id)}</td><td>${escapeText(item.result)}</td></tr>`).join('')}</tbody></table>${filtered.length?'':'<p>No audit entries match the current search and filters.</p>'}`;
}

/* Month-end bills: attach the seller's bill to a delivered order and download the month's document pack.
   Self-contained: reacts only to data-md-* attributes, never to the existing data-action handlers. */
let monthEndMonth = '';
/* "Show" filter. Kept in the page address (?show=), so a reload or a bookmark keeps the choice. */
const MONTH_END_SHOW = {all:'All paid orders', delivered:'Delivered only', 'not-delivered':'Not delivered only'};
function monthEndShow(){
  const value=new URLSearchParams(location.search).get('show');
  return Object.prototype.hasOwnProperty.call(MONTH_END_SHOW,value)?value:'all';
}
function monthEndRememberShow(value){
  const url=new URL(location.href);
  if(value==='all')url.searchParams.delete('show');else url.searchParams.set('show',value);
  history.replaceState(null,'',url);
}
/* Hides rows rather than redrawing, so amounts typed but not saved yet are kept. */
function monthEndApplyShow(){
  const content=byId('content'),show=monthEndShow();
  let visible=0;
  content.querySelectorAll('tr[data-md-delivered]').forEach(row=>{
    row.hidden=show!=='all'&&(row.dataset.mdDelivered==='yes')!==(show==='delivered');
    if(!row.hidden)visible+=1;
  });
  const table=content.querySelector('.month-end-scroll'),empty=content.querySelector('[data-md-empty]');
  if(table)table.hidden=!visible;
  if(empty)empty.hidden=!table||visible>0;
  content.querySelectorAll('[data-md-action="export"], [data-md-action="profit-csv"]').forEach(button=>{button.disabled=!visible;});
}
const MONTH_END_MAX_BYTES = 5 * 1024 * 1024;
const MONTH_END_TYPES = {pdf:'application/pdf', jpg:'image/jpeg', jpeg:'image/jpeg', png:'image/png'};
function monthEndSize(bytes){const n=Number(bytes)||0;return n>=1048576?(n/1048576).toFixed(1)+' MB':Math.max(1,Math.round(n/1024))+' KB';}
function monthEndNotice(message){const target=byId('app-status');if(target)target.textContent=message||'';}
function monthEndType(file){
  const extension=String(file.name||'').split('.').pop().toLowerCase();
  const byName=MONTH_END_TYPES[extension];
  return Object.values(MONTH_END_TYPES).includes(file.type)?file.type:byName||'';
}
function monthEndBase64(file){
  return new Promise((resolve,reject)=>{
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',')[1]||'');
    reader.onerror=()=>reject(new Error('The file could not be read.'));
    reader.readAsDataURL(file);
  });
}
async function monthEndDownload(path,filename,expectedPrefix){
  const response=await fetch(path,{method:'GET',credentials:'include'});
  if(!response.ok){
    const payload=await response.json().catch(()=>({}));
    throw new Error(payload.error||'Download failed.');
  }
  if(expectedPrefix&&!(response.headers.get('Content-Type')||'').toLowerCase().startsWith(expectedPrefix)){
    throw new Error('The admin service did not return the expected file.');
  }
  const blobUrl=URL.createObjectURL(await response.blob());
  const link=document.createElement('a');
  link.href=blobUrl;link.download=filename;
  document.body.appendChild(link);
  try{link.click();}finally{link.remove();window.setTimeout(()=>URL.revokeObjectURL(blobUrl),30000);}
}
function monthEndBillRow(order,bill){
  return `<li><button type="button" class="secondary" data-md-action="download-bill" data-order-id="${escapeText(order.orderId)}" data-bill-id="${escapeText(bill.id)}" data-file-name="${escapeText(bill.fileName)}">${escapeText(bill.fileName)}</button> <small>${escapeText(monthEndSize(bill.sizeBytes))}${bill.billNumber?' · bill '+escapeText(bill.billNumber):''}${bill.storeName?' · '+escapeText(bill.storeName):''}</small> <button type="button" class="secondary" data-md-action="void-bill" data-order-id="${escapeText(order.orderId)}" data-bill-id="${escapeText(bill.id)}">Remove</button></li>`;
}
/* Team note per listed order. Unsaved text survives redraws and is always shown beside the saved note. */
const monthEndNoteDrafts=new Map(); // orderId -> {text, base: the saved note the typing started from}
const monthEndNoteSaved=new Map(); // orderId -> the note as last read from the server
function monthEndNoteState(orderId){
  if(!monthEndNoteDrafts.has(orderId))return '';
  const saved=monthEndNoteSaved.get(orderId)||'';
  return saved?'Not saved. Saved note now: "'+saved+'"':'Not saved. No note is saved yet.';
}
function monthEndNoteCell(order){
  const id=order.orderId,saved=order.note||'';
  monthEndNoteSaved.set(id,saved);
  if(monthEndNoteDrafts.get(id)?.text===saved)monthEndNoteDrafts.delete(id);
  const draft=monthEndNoteDrafts.get(id);
  return `<td><form class="month-end-note" data-md-note data-order-id="${escapeText(id)}"><small><strong>${escapeText(id)}</strong></small><textarea name="note" maxlength="500" rows="3" placeholder="Note" aria-label="Note for ${escapeText(id)}">${escapeText(draft?draft.text:saved)}</textarea><button type="submit" class="secondary">Save note</button><button type="button" class="secondary" data-md-note-discard${draft?'':' hidden'}>Discard typed text</button><small data-md-note-state role="status">${escapeText(monthEndNoteState(id))}</small></form></td>`;
}
function monthEndOrderRow(order,limits){
  const stores=Array.isArray(order.stores)?order.stores:[];
  const bills=Array.isArray(order.bills)?order.bills:[];
  const storeChoice=stores.length>1?`<label>Store <select name="storeId" required><option value="">Choose store</option>${stores.map(store=>`<option value="${escapeText(store.storeId)}">${escapeText(store.storeName)}</option>`).join('')}</select></label> `:'';
  const canAdd=bills.length<(limits.maxBillsPerOrder||5);
  const form=canAdd?`<details><summary>Add seller bill</summary><form data-md-upload data-order-id="${escapeText(order.orderId)}"><label>File (PDF, JPG or PNG, up to 5 MB) <input type="file" name="file" accept="application/pdf,image/jpeg,image/png" required></label> ${storeChoice}<label>Bill number <input name="billNumber" maxlength="40" placeholder="optional"></label> <label>Note <input name="note" maxlength="200" placeholder="optional"></label> <button type="submit">Upload</button></form></details>`:'<small>Limit reached</small>';
  const delivery=order.delivered
    ?'<span class="status-badge tone-green">Delivered</span>'
    :`<span class="status-badge tone-amber">Not delivered – ${escapeText(order.orderStatus)}</span>`;
  const receipt=order.delivered
    ?`<button type="button" class="secondary" data-md-action="download-receipt" data-order-id="${escapeText(order.orderId)}">Receipt</button>`
    :'<small>After delivery</small>';
  return `<tr data-md-delivered="${order.delivered?'yes':'no'}"><td><strong>${escapeText(order.orderId)}</strong></td><td>${escapeText(order.orderedDate)}</td><td>${order.delivered?escapeText(order.deliveredDate):'—'}</td><td>${delivery}</td><td>${escapeText(order.customerName||'-')}</td><td>${escapeText(stores.map(store=>store.storeName).join(', '))}${(order.noGstShopStores||[]).length?`<p class="gst-badge gst-missing"><strong>No-GST shop</strong>: ${escapeText(order.noGstShopStores.join(', '))}<br><small>No input GST can be claimed</small></p>`:''}</td><td>${escapeText(order.paymentLabel||'Not recorded')}</td><td>Rs ${escapeText(order.orderTotal)}</td><td>${receipt}</td><td>${bills.length?`<ul>${bills.map(bill=>monthEndBillRow(order,bill)).join('')}</ul>`:'<strong>Missing</strong>'}${form}</td>${monthEndNoteCell(order)}</tr>`;
}
async function renderMonthEnd(){
  if(!monthEndMonth)monthEndMonth=billingMonth;
  const data=await api('/api/admin/month-end?month='+encodeURIComponent(monthEndMonth));
  const summary=data.summary||{};const limits=data.limits||{};
  const orders=Array.isArray(data.orders)?data.orders:[];
  byId('content').innerHTML=`<h2>Month-end bills</h2><p>Delivered orders are grouped by order date (IST, Asia/Kolkata), even if delivered in a later month. Attach the seller's bill, then download the selected order-month as one ZIP: order list, customer invoices and seller bills. This is a document archive, not a tax or accounting report.</p><label>Month <input type="month" data-md-month value="${escapeText(data.month||monthEndMonth)}"></label> <button type="button" data-md-action="export"${orders.length?'':' disabled'}>Download month-end ZIP</button><div class="facts"><div class="fact"><small>Delivered orders</small><strong>${escapeText(summary.orders||0)}</strong></div><div class="fact"><small>With seller bill</small><strong>${escapeText(summary.ordersWithSellerBill||0)}</strong></div><div class="fact"><small>Missing seller bill</small><strong>${escapeText(summary.ordersMissingSellerBill||0)}</strong></div><div class="fact"><small>Order value</small><strong>Rs ${escapeText(summary.orderTotal||'0.00')}</strong></div></div>${orders.length?`<table><thead><tr><th>Order</th><th>Ordered</th><th>Delivered</th><th>Customer</th><th>Store</th><th>Payment</th><th>Total</th><th>Customer invoice</th><th>Seller bills</th><th>Note</th></tr></thead><tbody>${orders.map(order=>monthEndOrderRow(order,limits)).join('')}</tbody></table>`:'<p>No delivered orders placed in this month (IST).</p>'}`;
}
byId('content').addEventListener('change', event => {
  const control=event.target.closest?.('[data-md-month]');
  if(!control)return;
  if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(control.value))return;
  monthEndMonth=control.value;
  loadTab('month-end');
});
byId('content').addEventListener('submit', async event => {
  const form=event.target.closest?.('[data-md-upload]');
  if(!form)return;
  event.preventDefault();
  error('');monthEndNotice('');
  const button=form.querySelector('button[type="submit"]');
  try{
    const file=form.elements.file.files[0];
    if(!file)throw new Error('Choose a file to upload.');
    if(file.size<=0||file.size>MONTH_END_MAX_BYTES)throw new Error('The file must be between 1 byte and 5 MB.');
    const contentType=monthEndType(file);
    if(!contentType)throw new Error('Upload a PDF, JPG or PNG file.');
    if(button)button.disabled=true;
    monthEndNotice('Uploading…');
    await api('/api/admin/orders/'+encodeURIComponent(form.dataset.orderId)+'/seller-bills',{method:'POST',body:JSON.stringify({
      fileName:file.name,contentType,contentBase64:await monthEndBase64(file),
      storeId:form.elements.storeId?form.elements.storeId.value:'',
      billNumber:form.elements.billNumber.value,note:form.elements.note.value
    })});
    monthEndNotice('Seller bill uploaded.');
    await renderMonthEnd();
  }catch(failure){
    error(failure.message);monthEndNotice('');
    if(button)button.disabled=false;
  }
});
byId('content').addEventListener('click', async event => {
  const control=event.target.closest?.('[data-md-action]');
  if(!control)return;
  const action=control.dataset.mdAction;
  error('');
  try{
    if(action==='export'){
      control.disabled=true;monthEndNotice('Preparing the month-end ZIP… this can take a minute.');
      try{await monthEndDownload('/api/admin/month-end/export?month='+encodeURIComponent(monthEndMonth)+'&show='+monthEndShow(),'vibe4you-month-end-'+monthEndMonth+'.zip','application/zip');}
      finally{control.disabled=false;}
      monthEndNotice('Month-end ZIP downloaded.');return;
    }
    if(action==='download-bill'){
      await monthEndDownload('/api/admin/orders/'+encodeURIComponent(control.dataset.orderId)+'/seller-bills/'+encodeURIComponent(control.dataset.billId),control.dataset.fileName||'seller-bill','');
      return;
    }
    if(action==='download-receipt'){await downloadOrderReceipt(control.dataset.orderId);return;}
    if(action==='void-bill'){
      const values=await formDialog('Remove seller bill',[
        {name:'reason',label:'Reason for removal',required:true,minLength:3,maxLength:500},
      ],'Remove Bill');
      if(!values)return;
      const reason=String(values.reason||'').trim();
      if(reason.length<3)throw new Error('Enter a reason of at least 3 characters.');
      await api('/api/admin/orders/'+encodeURIComponent(control.dataset.orderId)+'/seller-bills/'+encodeURIComponent(control.dataset.billId)+'/void',{method:'POST',body:JSON.stringify({reason})});
      monthEndNotice('Seller bill removed (kept in the audit trail).');
      await renderMonthEnd();
    }
  }catch(failure){error(failure.message);monthEndNotice('');}
});

/* R-OD2: seller totals and GST, kept separate from seller-bill documents. */
function monthEndNoteShow(form, message) {
  const id = form.dataset.orderId;
  form.querySelector('[data-md-note-state]').textContent = message ?? monthEndNoteState(id);
  form.querySelector('[data-md-note-discard]').hidden = !monthEndNoteDrafts.has(id);
}
byId('content').addEventListener('input', event => {
  const form = event.target.closest?.('[data-md-note]');
  if (!form) return;
  const id = form.dataset.orderId;
  const text = form.elements.note.value;
  const saved = monthEndNoteSaved.get(id) || '';
  if (text === saved) monthEndNoteDrafts.delete(id);
  else monthEndNoteDrafts.set(id, { text, base: monthEndNoteDrafts.get(id)?.base ?? saved });
  monthEndNoteShow(form);
});
byId('content').addEventListener('click', event => {
  const form = event.target.closest?.('[data-md-note-discard]')?.closest('[data-md-note]');
  if (!form) return;
  monthEndNoteDrafts.delete(form.dataset.orderId);
  form.elements.note.value = monthEndNoteSaved.get(form.dataset.orderId) || '';
  monthEndNoteShow(form);
});
byId('content').addEventListener('submit', async event => {
  const sent = event.target.closest?.('[data-md-note]');
  if (!sent) return;
  event.preventDefault();
  error(''); monthEndNotice('');
  const orderId = sent.dataset.orderId;
  const note = sent.elements.note.value;
  const draft = monthEndNoteDrafts.get(orderId);
  const previous = draft ? draft.base : (monthEndNoteSaved.get(orderId) || '');
  const button = sent.querySelector('button[type="submit"]');
  // the table may have been redrawn while waiting
  const current = () => byId('content').querySelector(`[data-md-note][data-order-id="${CSS.escape(orderId)}"]`) || sent;
  button.disabled = true;
  try {
    const result = await api('/api/admin/orders/' + encodeURIComponent(orderId) + '/note', { method: 'POST', body: JSON.stringify({ note, previous }) });
    monthEndNoteSaved.set(orderId, result.note);
    const typed = monthEndNoteDrafts.get(orderId);
    if (typed && typed.text !== note) typed.base = result.note;
    else { monthEndNoteDrafts.delete(orderId); current().elements.note.value = result.note; }
    monthEndNoteShow(current(), monthEndNoteDrafts.has(orderId) ? undefined : 'Saved.');
    monthEndNotice('Note saved for ' + orderId + '.');
  } catch (failure) {
    // read the note as it is now, so a note changed elsewhere is seen before it can be replaced
    try {
      const latest = await api('/api/admin/month-end?month=' + encodeURIComponent(monthEndMonth));
      const row = (latest.orders || []).find(item => item.orderId === orderId);
      if (row) {
        monthEndNoteSaved.set(orderId, row.note || '');
        const text = current().elements.note.value;
        if (text === (row.note || '')) monthEndNoteDrafts.delete(orderId);
        else monthEndNoteDrafts.set(orderId, { text, base: row.note || '' });
      }
    } catch (ignored) { /* the first failure is the one to report */ }
    monthEndNoteShow(current(), (failure.message + ' ' + monthEndNoteState(orderId)).trim());
    error(failure.message);
  } finally {
    button.disabled = false;
  }
});
window.addEventListener('beforeunload', event => {
  if (monthEndNoteDrafts.size) { event.preventDefault(); event.returnValue = ''; }
});
byId('logout').addEventListener('click', () => monthEndNoteDrafts.clear());
function monthEndMoney(value) {
  return value === null || value === undefined ? 'Pending' : 'Rs ' + escapeText(value);
}
function monthEndProfitRow(order, limits, index) {
  const original = monthEndOrderRow(order, limits);
  const totalCell = `<td>Rs ${escapeText(order.orderTotal)}</td>`;
  const formId = 'md-profit-' + index;
  const verified = order.customerGstStatus === 'verified';
  const needs = '<strong class="gst-needs-verification">GST Verification Required</strong>';
  const reasons = (order.customerGstReasons || []).map(reason => gstReasonText(reason)).join(' ');
  const gstCell = verified
    ? `<td>Rs ${escapeText(order.customerGst)} <small>(${escapeText(order.customerGstLabel)})</small></td>`
    : `<td>${needs}${order.goodsGstVerified != null ? `<small>GST verified on the products: Rs ${escapeText(order.goodsGstVerified)}</small>` : ''}${reasons ? `<small>${escapeText(reasons)}</small>` : ''}</td>`;
  const gstDependent = value => value === null || value === undefined ? (verified ? 'Pending' : needs) : 'Rs ' + escapeText(value);
  const inputNote = order.inputGstLabel ? ` <small>(${escapeText(order.inputGstLabel)})</small>` : '';
  const notCounted = '<td><small>Not in totals (not delivered)</small></td>';
  const counted = cell => order.delivered ? cell : notCounted;
  const supplier = `<td class="supplier-details">` +
    `<input form="${formId}" name="supplierGstin" maxlength="15" autocapitalize="characters" placeholder="Supplier GSTIN" value="${escapeText(order.supplierGstin ?? '')}" aria-label="Supplier GSTIN for ${escapeText(order.orderId)}">` +
    `<input form="${formId}" name="supplierInvoiceNo" maxlength="16" placeholder="Supplier invoice no." value="${escapeText(order.supplierInvoiceNo ?? '')}" aria-label="Supplier invoice number for ${escapeText(order.orderId)}">` +
    `<input form="${formId}" type="date" name="supplierInvoiceDate" value="${escapeText(order.supplierInvoiceDate ?? '')}" aria-label="Supplier invoice date for ${escapeText(order.orderId)}"></td>`;
  const financialCells =
    `<td>Rs ${escapeText(order.orderTotal)}</td>` + counted(gstCell) +
    `<td>${monthEndMoney(order.customerDeliveryCharge)}</td>` +
    `<td><form id="${formId}" data-md-profit data-order-id="${escapeText(order.orderId)}"><input type="number" name="sellerTotal" min="0" max="99999999.99" step="0.01" inputmode="decimal" value="${escapeText(order.sellerTotal ?? '')}" placeholder="Seller total" aria-label="Seller total incl. GST for ${escapeText(order.orderId)}" required></form></td>` +
    `<td><input type="number" form="${formId}" name="sellerGst" min="0" max="99999999.99" step="0.01" inputmode="decimal" value="${escapeText(order.sellerGst ?? '')}" placeholder="Seller GST" aria-label="Seller GST for ${escapeText(order.orderId)}" required></td>` +
    supplier +
    `<td><input type="number" form="${formId}" name="deliveryCost" min="0" max="99999999.99" step="0.01" inputmode="decimal" value="${escapeText(order.deliveryCost ?? '')}" placeholder="Delivery cost" aria-label="Delivery charge paid by us for ${escapeText(order.orderId)}"><button form="${formId}" type="submit" class="secondary">Save</button></td>` +
    counted(`<td title="Seller GST counted only with a seller bill plus supplier GSTIN and invoice details">${monthEndMoney(order.inputGstEligible)}${inputNote}</td>`) +
    counted(`<td title="Output GST minus eligible input GST">${gstDependent(order.netGst)}</td>`) +
    counted(`<td title="(Customer total - customer GST) - (seller total - seller GST) - delivery cost">${gstDependent(order.profitBeforeGst)}</td>`) +
    counted(`<td title="Customer total minus seller total minus our delivery cost">${monthEndMoney(order.profitWithGst)}</td>`) +
    counted(`<td title="Profit including GST minus net GST">${gstDependent(order.profitAfterGst)}</td>`);
  return original.replace(totalCell, financialCells);
}
function monthEndProfitSummary(value, complete, count, total) {
  if (value === null || value === undefined) return `Pending (0/${total} orders)`;
  return `${monthEndMoney(value)}${complete ? '' : ' (partial ' + count + '/' + total + ' orders)'}`;
}
renderMonthEnd = async function() {
  if (!monthEndMonth) monthEndMonth = billingMonth;
  const data = await api('/api/admin/month-end?month=' + encodeURIComponent(monthEndMonth));
  const summary = data.summary || {};
  const limits = data.limits || {};
  const orders = Array.isArray(data.orders) ? data.orders : [];
  const total = Number(summary.profitOrdersTotal || 0); // delivered orders only
  const openCount = Number(summary.paidNotDelivered || 0);
  byId('content').innerHTML =
    '<h2>Month-end bills &amp; profit</h2>' +
    '<p>Delivered orders, and paid orders not delivered yet, are listed by order date (IST, Asia/Kolkata), not delivery date. The cards and totals count delivered orders only; a paid order joins them once it is marked Delivered. Customer GST comes automatically from the GST you set in Shop Products (issued invoice first, then the checkout snapshot of the order, then the GST in force on the order date); it is never counted as zero when it cannot be verified. Seller totals and seller GST must be entered from actual supplier bills; both totals include GST. Seller GST counts as input credit only when a seller bill is attached and the supplier GSTIN, invoice number and date are recorded. Customer delivery charge is already included in Customer Total. Enter the delivery charge paid by Vibe4You, including zero when none. Other fees and expenses are excluded. Not a GST return.</p>' +
    `<label>Month <input type="month" data-md-month value="${escapeText(data.month || monthEndMonth)}"></label> ` +
    `<button type="button" data-md-action="export"${orders.length ? '' : ' disabled'}>Download month-end ZIP</button> ` +
    `<button type="button" data-md-action="profit-csv"${orders.length ? '' : ' disabled'}>Download profit CSV</button> ` +
    `<button type="button" data-md-action="ca-csv"${total ? '' : ' disabled'}>Download online payments for CA</button>` +
    '<div class="facts">' +
    `<div class="fact"><small>Delivered orders</small><strong>${escapeText(summary.orders || 0)}</strong></div>` +
    `<div class="fact"><small>With seller bill</small><strong>${escapeText(summary.ordersWithSellerBill || 0)}</strong></div>` +
    `<div class="fact"><small>Missing seller bill</small><strong>${escapeText(summary.ordersMissingSellerBill || 0)}</strong></div>` +
    `<div class="fact"><small>Customer total</small><strong>${monthEndMoney(summary.orderTotal || '0.00')}</strong></div>` +
    `<div class="fact"><small>Output GST (verified ${escapeText(summary.customerGstVerifiedOrders || 0)}/${escapeText(total)} orders)</small><strong>${monthEndMoney(summary.outputGst)}</strong></div>` +
    `<div class="fact"><small>Input GST (eligible)</small><strong>${monthEndProfitSummary(summary.inputGstEligible, (summary.sellerTotalsEntered || 0) === total, summary.sellerTotalsEntered || 0, total)}</strong></div>` +
    `<div class="fact"><small>Net GST (output - input)</small><strong>${monthEndProfitSummary(summary.netGst, (summary.netGstOrders || 0) === total, summary.netGstOrders || 0, total)}</strong></div>` +
    `<div class="fact"><small>Month profit before GST</small><strong>${monthEndProfitSummary(summary.monthProfitBeforeGst, summary.profitBeforeGstComplete, summary.profitBeforeGstOrdersComplete || 0, total)}</strong></div>` +
    `<div class="fact"><small>Month profit with GST</small><strong>${monthEndProfitSummary(summary.monthProfitWithGst, summary.profitWithGstComplete, summary.profitRowsComplete || 0, total)}</strong></div>` +
    `<div class="fact"><small>Month profit after GST</small><strong>${monthEndProfitSummary(summary.monthProfitAfterGst, summary.profitAfterGstComplete, summary.afterGstOrdersComplete || 0, total)}</strong></div>` +
    `<div class="fact"><small>Paid, not delivered</small><strong>${escapeText(openCount)} ${openCount === 1 ? 'order' : 'orders'} · Rs ${escapeText(summary.paidNotDeliveredTotal || '0.00')}</strong></div>` +
    '</div>' +
    ((summary.gstVerificationRequiredOrders || 0) ? `<p class="gst-banner"><strong>${escapeText(summary.gstVerificationRequiredOrders)} order(s) need GST verification.</strong> They are never counted as zero GST and are left out of the GST and profit-after-GST totals. Each row says what is missing, usually a product with no GST set: set its GST / HSN in Shop Products and this page updates by itself, past orders included. Delivery and try-at-home charges follow the GST rate of the products.</p>` : '') +
    '<details class="month-end-formulas"><summary>How these figures are calculated</summary><ul>' + (Array.isArray(summary.formulas) ? summary.formulas.map(line => '<li>' + escapeText(line) + '</li>').join('') : '') + '</ul></details>' +
    `<p><label>Show <select data-md-show>${Object.entries(MONTH_END_SHOW).map(([value, label]) => `<option value="${value}"${value === monthEndShow() ? ' selected' : ''}>${label}</option>`).join('')}</select></label></p>` +
    (orders.length ?
      '<p data-md-empty hidden>No orders match this filter in this month.</p>' +
      '<div class="month-end-scroll"><table><thead><tr><th>Order</th><th>Ordered</th><th>Delivered</th><th>Delivery status</th><th>Customer</th><th>Store</th><th>Payment</th><th>Customer Total</th><th>Customer GST (Output)</th><th>Delivery charged to customer</th><th>Seller Total (enter)</th><th>Seller GST (enter)</th><th>Supplier GSTIN, invoice no. and date (needed to claim input GST)</th><th>Delivery charged to us (enter)</th><th>Input GST (eligible)</th><th>Net GST</th><th>Profit before GST</th><th>Profit (incl. GST)</th><th>Profit after GST</th><th>Customer invoice</th><th>Seller bills</th><th>Note</th></tr></thead><tbody>' +
      orders.map((order, index) => monthEndProfitRow(order, limits, index)).join('') +
      '</tbody></table></div>' :
      '<p>No delivered or paid orders placed in this month (IST).</p>');
  monthEndApplyShow();
};
byId('content').addEventListener('change', event => {
  const control = event.target.closest?.('[data-md-show]');
  if (!control) return;
  monthEndRememberShow(control.value);
  monthEndApplyShow();
});
byId('content').addEventListener('submit', async event => {
  const form = event.target.closest?.('[data-md-profit]');
  if (!form) return;
  event.preventDefault();
  error(''); monthEndNotice('');
  const button = form.querySelector('button[type="submit"]') ||
    byId('content').querySelector(`button[form="${form.id}"][type="submit"]`);
  try {
    const sellerTotal = String(form.elements.sellerTotal.value).trim();
    const sellerGst = String(form.elements.sellerGst.value).trim();
    const deliveryCost = String(form.elements.deliveryCost.value).trim();
    const amount = /^(?:0|[1-9][0-9]{0,7})(?:\.[0-9]{1,2})?$/;
    if (!amount.test(sellerTotal) || !amount.test(sellerGst)) throw new Error('Enter both seller amounts with up to two decimals.');
    if (deliveryCost && !amount.test(deliveryCost)) throw new Error('Enter a delivery cost with up to two decimals.');
    if (Math.round(Number(sellerGst) * 100) > Math.round(Number(sellerTotal) * 100)) throw new Error('Seller GST cannot exceed the seller total.');
    const supplierGstin = String(form.elements.supplierGstin.value).trim().toUpperCase();
    const supplierInvoiceNo = String(form.elements.supplierInvoiceNo.value).trim();
    const supplierInvoiceDate = String(form.elements.supplierInvoiceDate.value).trim();
    if (supplierGstin || supplierInvoiceNo || supplierInvoiceDate) {
      if (!/^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$/.test(supplierGstin)) throw new Error('Enter the supplier\u2019s 15-character GSTIN, or clear all three supplier fields.');
      if (!supplierInvoiceNo || !supplierInvoiceDate) throw new Error('Enter the supplier invoice number and date together with the GSTIN.');
    }
    if (button) button.disabled = true;
    await api('/api/admin/orders/' + encodeURIComponent(form.dataset.orderId) + '/profit', {
      method: 'POST', body: JSON.stringify({ sellerTotal, sellerGst, deliveryCost, supplierGstin, supplierInvoiceNo, supplierInvoiceDate })
    });
    await renderMonthEnd();
    monthEndNotice('Seller amounts saved.');
  } catch (failure) {
    error(failure.message); monthEndNotice('');
    if (button) button.disabled = false;
  }
});
byId('content').addEventListener('click', async event => {
  const control = event.target.closest?.('[data-md-action="profit-csv"]');
  if (!control) return;
  error(''); control.disabled = true;
  try {
    await monthEndDownload('/api/admin/month-end/profit-export?month=' + encodeURIComponent(monthEndMonth) + '&show=' + monthEndShow(),
      'vibe4you-month-profit-' + monthEndMonth + '.csv', 'text/csv');
    monthEndNotice('Profit CSV downloaded.');
  } catch (failure) {
    error(failure.message);
  } finally {
    control.disabled = false;
  }
});

byId('content').addEventListener('click', async event => {
  const control = event.target.closest?.('[data-md-action="ca-csv"]');
  if (!control) return;
  error(''); control.disabled = true;
  try {
    await monthEndDownload('/api/admin/month-end/ca-export?month=' + encodeURIComponent(monthEndMonth),
      'vibe4you-online-payments-' + monthEndMonth + '.csv', 'text/csv');
    monthEndNotice('Online payments file for the CA downloaded.');
  } catch (failure) {
    error(failure.message);
  } finally {
    control.disabled = false;
  }
});

api('/api/admin/me').then(result=>{csrfToken=result.csrfToken;showApp(result.admin);}).catch(showLogin);

// Partner spending ledger. Bills stay behind the existing admin session.
let budgetMonth = '';
const budgetMoney = paise => new Intl.NumberFormat('en-IN', {style:'currency',currency:'INR'}).format(paise/100);
function budgetToday(){
  const parts=Object.fromEntries(new Intl.DateTimeFormat('en-IN',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(p=>[p.type,p.value]));
  return parts.year+'-'+parts.month+'-'+parts.day;
}
function budgetReadBill(file){
  return new Promise((resolve,reject)=>{
    if (!file) return resolve(null);
    if(file.size>5*1024*1024) return reject(new Error('Bill must be at most 5 MB.'));
    const reader=new FileReader();
    reader.onload=()=>resolve(String(reader.result).split(',',2)[1]);
    reader.onerror=()=>reject(new Error('Could not read bill.'));
    reader.readAsDataURL(file);
  });
}
async function renderPartnerBudget(){
  const requestedMonth=budgetMonth;
  const data=await api('/api/admin/partner-budget?month='+encodeURIComponent(requestedMonth));
  if(activeTab!=='budget'||budgetMonth!==requestedMonth)return;
  const options=Object.entries(data.partners).map(([key,label])=>'<option value="'+escapeText(key)+'">'+escapeText(label)+'</option>').join('');
  const categories=data.categories.map(label=>'<option>'+escapeText(label)+'</option>').join('');
  const cards=Object.entries(data.partners).map(([key,label])=>'<div class="fact"><small>'+escapeText(label)+' paid</small><strong>'+budgetMoney(data.partnerTotals[key]||0)+'</strong></div>').join('');
  const billLink=item=>'<a href="/api/admin/partner-budget/'+encodeURIComponent(item.id)+'/bill" target="_blank" rel="noopener">View bill</a>';
  const rows=data.expenses.map(item=>'<tr><td>'+escapeText(item.expense_date)+'</td><td>'+escapeText(data.partners[item.partner])+'</td><td>'+escapeText(item.category)+'</td><td>'+escapeText(item.description)+'</td><td>'+budgetMoney(item.amount_paise)+'</td><td>'+(item.bill_type?billLink(item):'No bill')+'</td><td><button type="button" data-budget-edit="'+escapeText(item.id)+'">Edit</button> <button type="button" class="danger" data-budget-delete="'+escapeText(item.id)+'">Delete</button></td></tr>').join('');
  byId('content').innerHTML='<h2>Budget &amp; partner expenses</h2><p>Track actual business costs paid by each partner. These figures are spending records, not ownership shares or settlements.</p><label>Filter by month <input id="budget-month" type="month" value="'+escapeText(budgetMonth)+'"></label> <button type="button" id="budget-all">All time</button><div class="facts"><div class="fact"><small>Total business spending</small><strong>'+budgetMoney(data.totalPaise)+'</strong><small>'+data.count+' expenses</small></div>'+cards+'</div><div class="card"><h3 id="budget-form-title">Add expense</h3><form id="budget-form" aria-labelledby="budget-form-title"><label>Paid by <select name="partner" required><option value="">Choose partner</option>'+options+'</select></label><label>Expense date <input name="date" type="date" required value="'+budgetToday()+'" max="'+budgetToday()+'"></label><label>Category <select name="category" required><option value="">Select category</option>'+categories+'</select></label><label>Amount (INR) <input name="amount" type="number" min="0.01" max="999999999.99" step="0.01" required placeholder="0.00"></label><label>Expense description <textarea name="description" required maxlength="500" rows="2" placeholder="What was the money spent on?"></textarea></label><div id="budget-current-bill"></div><div id="budget-remove-bill" hidden><label class="bulk-select"><input name="removeBill" type="checkbox"> Remove current bill</label></div><label><span id="budget-bill-label">Upload bill (optional, up to 5 MB)</span> <input name="bill" type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg"></label><button type="submit">Save expense</button> <button type="button" id="budget-cancel-edit" hidden>Cancel edit</button><p id="budget-notice" role="status"></p></form></div><h3>Expense history</h3><p id="budget-history-notice" role="status"></p>'+(data.count>data.expenses.length?'<p>Showing the newest 500 records. Filter by month to view older records.</p>':'')+(rows?'<div class="month-end-scroll"><table><thead><tr><th>Date</th><th>Paid by</th><th>Category</th><th>Description</th><th>Amount</th><th>Bill</th><th>Actions</th></tr></thead><tbody>'+rows+'</tbody></table></div>':'<p>No expenses recorded for this period.</p>');
  // admin.css widens every .month-end-scroll table to 3000px for Month-end Bills; this table must fit the screen.
  const historyTable=byId('content').querySelector('.month-end-scroll table');
  if(historyTable)historyTable.style.minWidth='0';
  byId('budget-month').addEventListener('change',e=>{budgetMonth=e.target.value;loadTab('budget');});
  byId('budget-all').addEventListener('click',()=>{budgetMonth='';loadTab('budget');});
  const form=byId('budget-form');
  let requestId=crypto.randomUUID();
  let editing=null;
  let busy=false;
  const setBusy=value=>{
    busy=value;
    byId('content').querySelectorAll('button, #budget-month').forEach(control=>{control.disabled=value;});
  };
  byId('budget-cancel-edit').addEventListener('click',()=>{if(!busy)loadTab('budget');});
  byId('content').querySelectorAll('[data-budget-edit]').forEach(button=>button.addEventListener('click',()=>{
    if(busy)return;
    editing=data.expenses.find(item=>item.id===button.dataset.budgetEdit);
    form.reset();
    for(const [name,value] of Object.entries({partner:editing.partner,date:editing.expense_date,category:editing.category,amount:(editing.amount_paise/100).toFixed(2),description:editing.description}))form.elements[name].value=value;
    byId('budget-form-title').textContent='Edit expense';
    form.querySelector('button[type=submit]').textContent='Save changes';
    byId('budget-cancel-edit').hidden=false;
    byId('budget-current-bill').innerHTML=editing.bill_type?billLink(editing):'No bill attached. Upload one below.';
    byId('budget-remove-bill').hidden=!editing.bill_type;
    byId('budget-bill-label').textContent=editing.bill_type?'Replace bill (optional, up to 5 MB)':'Upload bill (optional, up to 5 MB)';
    byId('budget-notice').textContent='';
    form.scrollIntoView({behavior:'smooth',block:'start'});
    form.elements.partner.focus({preventScroll:true});
  }));
  form.elements.bill.addEventListener('change',()=>{if(form.elements.bill.files.length)form.elements.removeBill.checked=false;});
  form.elements.removeBill.addEventListener('change',()=>{if(form.elements.removeBill.checked)form.elements.bill.value='';});
  byId('content').querySelectorAll('[data-budget-delete]').forEach(button=>button.addEventListener('click',async()=>{
    if(busy)return;
    const item=data.expenses.find(expense=>expense.id===button.dataset.budgetDelete);
    setBusy(true);
    const approved=await formDialog('Delete this '+budgetMoney(item.amount_paise)+' expense from '+item.expense_date+"? This can't be undone.",[],'Delete expense');
    if(!approved){setBusy(false);return;}
    const notice=byId('budget-history-notice');
    notice.textContent='Deleting expense...';
    try{
      await api('/api/admin/partner-budget/'+encodeURIComponent(item.id),{method:'DELETE',body:JSON.stringify({revision:item.revision})});
      if(activeTab==='budget'&&form.isConnected)await loadTab('budget');
    }catch(cause){notice.textContent=cause.message;setBusy(false);}
  }));
  form.addEventListener('submit',async e=>{
    e.preventDefault();
    if(busy)return;
    setBusy(true);
    const notice=byId('budget-notice');
    notice.textContent='Saving expense...';
    try{
      const values=new FormData(form);
      const amount=String(values.get('amount'));
      const file=values.get('bill');
      const payload={partner:values.get('partner'),date:values.get('date'),category:values.get('category'),description:values.get('description'),amount,bill:await budgetReadBill(file&&file.size?file:null)};
      if(editing){payload.revision=editing.revision;payload.removeBill=values.get('removeBill')==='on';}
      else payload.requestId=requestId;
      await api('/api/admin/partner-budget'+(editing?'/'+encodeURIComponent(editing.id):''),{method:editing?'PATCH':'POST',body:JSON.stringify(payload)});
      if(activeTab==='budget' && form.isConnected){if(!editing)budgetMonth='';await loadTab('budget');}
    }catch(cause){notice.textContent=cause.message;setBusy(false);}
  });
}

