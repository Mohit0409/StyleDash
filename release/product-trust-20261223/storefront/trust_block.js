/* V4Y-TRUST-20261223 phase 1: helpers added to the product page file.  Display only: no cart, price, checkout or order code is touched.
   Every line shows only when a real value backs it.  The product fields named below exist only where the admin entered them:
   originalityConfirmed (true), warrantyPeriod (text), warrantyType (brand|seller|other), gstBillAvailable (true), boxContents (text),
   watchSpecs ({caseSize,strapMaterial,waterResistance,movement}) and photoLabels ({photo url: Box|Tag|Warranty card}).
   They exist only where the admin filled them in (Phase 3); a missing one hides its line. */
const __v4yReal=v=>typeof v==="string"&&v.trim()!==""&&!/^(not specified|not applicable|n\/?a|none|null|undefined|unknown|default|tbd|-+)$/i.test(v.trim());
/* Phase 5: whole-rupee prices with Indian commas (rounds like the order step, so the shown price is the charged price; MRP keeps its paise). */
const __v4yR=v=>{const n=Number(v);return Number.isFinite(n)?Math.round(n).toLocaleString("en-IN"):String(v??"")};
const __v4yN=v=>{const n=Number(v);return Number.isFinite(n)?n.toLocaleString("en-IN",{maximumFractionDigits:2}):String(v??"")};
const __v4yGen=/^(one ?size|free ?size|free|default|standard|std|n\/?a|na|-+)$/i;
/* Phase 2: a shop name is never shown on the product page.  A brand the seller typed as the shop's own name is not a brand, and the
   one sentence "Offered by <shop>, Neemuch." is cut from the text at display time (stored descriptions are not changed). */
const __v4yB=p=>{const b=typeof p.brand==="string"?p.brand.replace(/\s+/g," ").trim():"";if(!b)return"";const s=typeof p.storeName==="string"?p.storeName.replace(/\s+/g," ").trim():"";return s&&b.toLowerCase()===s.toLowerCase()?"":b};
const __v4yNoShop=(x,p)=>{if(typeof x!=="string"||!p||typeof p.storeName!=="string"||!p.storeName.trim())return x;const s=p.storeName.replace(/\s+/g," ").trim().replace(/[.*+?^${}()|[\]\\]/g,"\\$&");return x.replace(new RegExp("\\s*Offered by\\s+"+s+",\\s*Neemuch\\.?","gi"),"").trim()};
/* Owner settings.  NOT DECIDED = empty = the problem-order line stays hidden. */
const __V4Y_PROBLEM_REMEDY="";
const __V4Y_PROBLEM_WINDOW="";
const __v4yCss=()=>{if(document.getElementById("v4y-trust-style"))return;const s=document.createElement("style");s.id="v4y-trust-style";s.textContent=[
".v4y-tb{border:1px solid #d4d4d4;border-radius:16px;padding:14px 16px;font-size:12px;line-height:1.45;color:#404040;background:#fafafa}",
"html.dark .v4y-tb{border-color:#404040;background:rgba(38,38,38,.55);color:#d4d4d4}",
".v4y-tb ul{list-style:none;margin:0;padding:0;display:grid;gap:8px}",
".v4y-tb li{display:flex;gap:8px;align-items:flex-start;font-weight:600}",
".v4y-tb li svg{flex:none;margin-top:1px;color:#16a34a}",
"html.dark .v4y-tb li svg{color:#a3e635}",
".v4y-tb a{color:inherit;font-weight:800;text-decoration:underline}",
".v4y-tb .v4y-tb-note{margin:10px 0 0;padding-top:10px;border-top:1px solid #e5e5e5}",
"html.dark .v4y-tb .v4y-tb-note{border-top-color:#404040}",
".v4y-tb-links{display:flex;flex-wrap:wrap;gap:0 18px}",
".v4y-tb-seller{margin-top:8px;padding:10px 12px;border-radius:12px;background:rgba(0,0,0,.05);display:grid;gap:4px;font-weight:600}",
"html.dark .v4y-tb-seller{background:rgba(255,255,255,.07)}",
".v4y-tb-link{display:inline-block;margin-top:10px;min-height:32px;padding:0;border:0;background:none;color:inherit;font:inherit;font-weight:800;text-decoration:underline;cursor:pointer}",
".v4y-sa{border:1px solid #d4d4d4;border-radius:24px;padding:20px;display:grid;gap:14px;scroll-margin-top:96px}",
"html.dark .v4y-sa{border-color:#404040}",
".v4y-sa h2{margin:0;font-size:20px;font-weight:900}",
".v4y-sa p{margin:0;font-size:13px;color:#525252}",
"html.dark .v4y-sa p{color:#a3a3a3}",
".v4y-sa-thumbs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px}",
".v4y-sa-thumb{position:relative;display:block;aspect-ratio:9/16;border:0;padding:0;border-radius:12px;overflow:hidden;background:linear-gradient(160deg,#404040,#171717);cursor:pointer}",
".v4y-sa-thumb img{width:100%;height:100%;object-fit:cover;display:block}",
".v4y-sa-thumb span{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;color:#fff}",
".v4y-sa-thumb span i{display:flex;align-items:center;justify-content:center;width:34px;height:34px;border-radius:9999px;background:rgba(0,0,0,.55)}",
".v4y-sa-actions{display:flex;flex-wrap:wrap;gap:10px}",
".v4y-sa-btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:0 18px;border-radius:14px;font-size:13px;font-weight:800;text-decoration:none;cursor:pointer;border:1px solid #171717;background:#171717;color:#fff}",
".v4y-sa-btn.v4y-sa-ig{background:transparent;color:#171717}",
"html.dark .v4y-sa-btn{border-color:#a3e635;background:#a3e635;color:#171717}",
"html.dark .v4y-sa-btn.v4y-sa-ig{background:transparent;color:#a3e635}",
".v4y-sa-btn:focus-visible,.v4y-sa-thumb:focus-visible,.v4y-tb-link:focus-visible{outline:3px solid #84cc16;outline-offset:2px}",
"html.v4y-pp .v4y-social{left:auto;right:12px}",
"html.v4y-pp .v4y-social .v4y-ig,html.v4y-pp .v4y-social .v4y-stories-btn{display:none!important}",
".v4y-pl-host{position:relative}",
".v4y-pl{position:absolute;left:8px;bottom:8px;max-width:calc(100% - 16px);padding:3px 9px;border-radius:9999px;background:rgba(10,10,10,.82);color:#fff;font-size:11px;font-weight:800;line-height:1.3;pointer-events:none}",
".v4y-pl.v4y-pl-t{left:4px;right:4px;bottom:4px;max-width:none;padding:2px 3px;border-radius:6px;text-align:center;font-size:9px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}",
"html.v4y-pp .v4y-deals .v4y-store{display:none!important}"
].join("\n");document.head.appendChild(s)};
/* The same rule as the other analytics scripts: nothing is sent unless the customer accepted analytics. */
const __v4yTrack=(n,p)=>{try{if(window.localStorage.getItem("vibe4you_analytics_consent_v1")!=="accepted")return;typeof window.gtag==="function"&&window.gtag("event",n,p);typeof window.fbq==="function"&&window.fbq("trackCustom",n,p)}catch(_){}};
let __v4yPay=null;
const __v4yPayCfg=()=>__v4yPay||(__v4yPay=fetch("/api/payments/cashfree/config",{credentials:"same-origin",headers:{Accept:"application/json"}}).then(r=>r.ok?r.json():{enabled:!1}).then(b=>({enabled:!!(b&&b.enabled===!0)})).catch(()=>{__v4yPay=null;return{enabled:!1}}));
let __v4ySt=null;
const __v4yStories=()=>__v4ySt||(__v4ySt=fetch("/api/stories",{credentials:"same-origin",headers:{Accept:"application/json"}}).then(r=>r.ok?r.json():null).then(b=>b&&b.success===!0&&Array.isArray(b.stories)?b.stories.filter(s=>s&&typeof s.url==="string"&&s.url.indexOf("/media/")===0&&(s.kind==="image"||s.kind==="video")):[]).catch(()=>{__v4ySt=null;return[]}));
const __v4yTick=()=>e.jsx("svg",{viewBox:"0 0 24 24",width:16,height:16,fill:"none",stroke:"currentColor",strokeWidth:2.5,strokeLinecap:"round",strokeLinejoin:"round","aria-hidden":"true",children:e.jsx("path",{d:"M20 6 9 17l-5-5"})});
/* Phase 3: photo labels (a small chip on photos the admin marked Box, Tag or Warranty card) and the optional product information lines. */
const __v4yPL=(p,url,kind)=>{const l=p&&p.photoLabels&&typeof p.photoLabels==="object"?p.photoLabels[url]:null;return l==="Box"||l==="Tag"||l==="Warranty card"?e.jsx("span",{className:"v4y-pl"+(kind==="thumb"?" v4y-pl-t":""),"data-testid":"photo-label",children:l}):null};
const __v4yInfo=({product:p})=>{
  __v4yCss();
  const ws=p.watchSpecs&&typeof p.watchSpecs==="object"?p.watchSpecs:{};
  const typeText={brand:"Brand warranty",seller:"Seller warranty",other:"Warranty"}[p.warrantyType];
  const items=[];
  if(__v4yReal(p.boxContents))items.push(["box","In the box:",p.boxContents.trim(),!0]);
  if(__v4yReal(ws.caseSize))items.push(["case","Case size:",ws.caseSize.trim()]);
  if(__v4yReal(ws.strapMaterial))items.push(["strap","Strap material:",ws.strapMaterial.trim()]);
  if(__v4yReal(ws.waterResistance))items.push(["water","Water resistance:",ws.waterResistance.trim()]);
  if(__v4yReal(ws.movement))items.push(["move","Movement:",ws.movement.trim()]);
  if(typeText&&!__v4yReal(p.warrantyPeriod))items.push(["wtype","Warranty:",typeText]);
  return items.length?e.jsx(a.Fragment,{children:items.map(i=>e.jsxs("p",{"data-testid":"info-"+i[0],style:i[3]?{whiteSpace:"pre-line"}:void 0,children:[e.jsx("strong",{children:i[1]})," ",i[2]]},i[0]))}):null};
const __v4yFlag=()=>(a.useEffect(()=>{__v4yCss();const r=document.documentElement;r.classList.add("v4y-pp");return()=>r.classList.remove("v4y-pp")},[]),null);
const __v4yTB=({product:p})=>{
  const[pay,setPay]=a.useState(null),[sOpen,setSOpen]=a.useState(!1),[seller,setSeller]=a.useState(null),[sErr,setSErr]=a.useState(!1);
  a.useEffect(()=>{__v4yCss();let off=!1;__v4yPayCfg().then(v=>{off||setPay(v)});return()=>{off=!0}},[]);
  const rows=[];
  const brand=__v4yB(p);
  if(p.originalityConfirmed===!0&&brand)rows.push(["orig","Original "+brand+" product"]);
  if(p.authorisedDealer===!0&&brand)rows.push(["dealer","Sourced from an authorised "+brand+" dealer"]);
  if(__v4yReal(p.warrantyPeriod))rows.push(["war",p.warrantyPeriod.trim()+(p.warrantyType==="brand"?" brand warranty":p.warrantyType==="seller"?" seller warranty":" warranty")]);
  if(p.gstBillAvailable===!0)rows.push(["gst","GST bill included"]);
  rows.push(["cod","Cash on Delivery available in Neemuch"]);
  rows.push(["vid","Video of your actual item before dispatch"]);
  const wa="https://wa.me/918085810758?text="+encodeURIComponent("Hi Vibe4You, I need help with "+(p.name||""));
  const promise=__V4Y_PROBLEM_REMEDY&&__V4Y_PROBLEM_WINDOW?"Wrong, damaged or defective item? WhatsApp us within "+__V4Y_PROBLEM_WINDOW+" for a "+__V4Y_PROBLEM_REMEDY+".":"";
  const toggleSeller=()=>{const n=!sOpen;setSOpen(n);if(n&&!seller&&!sErr)fetch("/api/shop-products/seller?slug="+encodeURIComponent(p.slug),{credentials:"same-origin",headers:{Accept:"application/json"}}).then(r=>r.ok?r.json():null).then(b=>{b&&b.success===!0&&b.seller?setSeller(b.seller):setSErr(!0)}).catch(()=>setSErr(!0))};
  const scroll=()=>{const t=document.getElementById("v4y-in-action");if(t)t.scrollIntoView({behavior:window.matchMedia&&window.matchMedia("(prefers-reduced-motion: reduce)").matches?"auto":"smooth",block:"start"})};
  return e.jsxs("div",{className:"v4y-tb","data-testid":"trust-box",children:[
    e.jsx("ul",{"aria-label":"Why buy from Vibe4You",children:[...rows.map(r=>e.jsxs("li",{children:[e.jsx(__v4yTick,{}),e.jsx("span",{children:r[1]})]},r[0])),
      e.jsxs("li",{children:[e.jsx(__v4yTick,{}),e.jsxs("span",{children:["Need help? ",e.jsx("a",{href:wa,target:"_blank",rel:"noopener noreferrer",children:"WhatsApp 80858 10758"})]})]},"help")]}),
    pay&&e.jsxs("p",{className:"v4y-tb-note","data-testid":"trust-payments",children:[e.jsx("strong",{children:"Pay with: "}),pay.enabled?"Cash on Delivery, UPI, cards or netbanking":"Cash on Delivery"]}),
    promise&&e.jsx("p",{className:"v4y-tb-note","data-testid":"trust-problem",children:promise}),
    e.jsxs("div",{className:"v4y-tb-links",children:[
      e.jsx("button",{type:"button",className:"v4y-tb-link",onClick:scroll,children:"See our stories and Instagram"}),
      p.sellerDetailsAvailable===!0&&e.jsx("button",{type:"button",className:"v4y-tb-link","aria-expanded":sOpen,"aria-controls":"v4y-seller-panel",onClick:toggleSeller,children:"Seller details"})]}),
    sOpen&&e.jsx("div",{id:"v4y-seller-panel",className:"v4y-tb-seller",role:"region","aria-label":"Seller details","data-testid":"seller-panel",children:sErr?e.jsx("span",{children:"Seller details could not be loaded. Please try again."}):seller?[
      e.jsxs("span",{children:[e.jsx("strong",{children:"Seller: "}),seller.name]},"n"),
      e.jsxs("span",{children:[e.jsx("strong",{children:"Address: "}),[seller.address,seller.city,[seller.state,seller.pincode].filter(Boolean).join(" ")].filter(Boolean).join(", ")]},"a"),
      seller.phone&&e.jsxs("span",{children:[e.jsx("strong",{children:"Phone: "}),e.jsx("a",{href:"tel:"+seller.phone.replace(/[^\d+]/g,""),children:seller.phone})]},"p"),
      seller.email&&e.jsxs("span",{children:[e.jsx("strong",{children:"Email: "}),e.jsx("a",{href:"mailto:"+seller.email,children:seller.email})]},"m")]:e.jsx("span",{children:"Loading\u2026"})})]})};
const __v4ySA=()=>{
  const ref=a.useRef(null),[list,setList]=a.useState(null);
  a.useEffect(()=>{__v4yCss();let off=!1;const go=()=>{__v4yStories().then(l=>{off||setList(l)})};
    if(typeof IntersectionObserver!=="function"){go();return()=>{off=!0}}
    const io=new IntersectionObserver(es=>{if(es.some(x=>x.isIntersecting)){io.disconnect();go()}},{rootMargin:"600px 0px"});
    ref.current&&io.observe(ref.current);return()=>{off=!0;io.disconnect()}},[]);
  const open=()=>{__v4yTrack("v4y_stories_click",{location:"product_page"});const b=document.querySelector(".v4y-stories-btn");b&&b.click()};
  const have=Array.isArray(list)&&list.length>0,shown=have?list.slice(0,4):[];
  return e.jsxs("section",{id:"v4y-in-action",ref,className:"v4y-sa","aria-labelledby":"v4y-sa-h","data-testid":"in-action",children:[
    e.jsx("h2",{id:"v4y-sa-h",children:"See Vibe4You in action"}),
    e.jsx("p",{children:"New to Vibe4You? Watch our stories and see our latest updates on Instagram."}),
    have&&e.jsx("div",{className:"v4y-sa-thumbs",children:shown.map((s,i)=>e.jsx("button",{type:"button",className:"v4y-sa-thumb",onClick:open,"aria-label":"Watch our stories",children:s.kind==="image"?e.jsx("img",{src:s.url,alt:"",loading:"lazy",decoding:"async",width:90,height:160}):e.jsx("span",{children:e.jsx("i",{children:e.jsx("svg",{viewBox:"0 0 24 24",width:16,height:16,fill:"currentColor","aria-hidden":"true",children:e.jsx("path",{d:"M8 5v14l11-7z"})})})})},s.id||i))}),
    e.jsxs("div",{className:"v4y-sa-actions",children:[
      have&&e.jsx("button",{type:"button",className:"v4y-sa-btn",onClick:open,children:"Watch our stories"}),
      e.jsx("a",{className:"v4y-sa-btn v4y-sa-ig",href:"https://www.instagram.com/vibe44you/",target:"_blank",rel:"noopener noreferrer",onClick:()=>__v4yTrack("v4y_instagram_click",{location:"product_page"}),children:"Follow us on Instagram"})]})]})};
