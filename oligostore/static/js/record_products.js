/* Permission-scoped directory of stored records, loaded only while visible. */
function createRecordProducts(data, cell, updateAddress, redraw) {
  "use strict";
  const $ = id=>document.getElementById(id);
  const input = $("products-query"), order = $("products-order");
  const body = $("products-rows"), status = $("products-status"), pages = $("products-pages");
  const prev = $("products-prev"), next = $("products-next"), count = $("products-count");
  const toggle = $("products-visible"), choice = $("product-choice"), summary = $("product-summary");
  let page = 1, timer, request, pagesTotal, selectedKey, selected;
  let intervals = [];
  const coordinates = f => f.start+"–"+f.end+(f.start>f.end ? " · crosses origin" : "");
  const lengthText = item => item.length ? item.length.toLocaleString()+" bp" : "—";
  function projectLinks(parent, product) {
    for (const project of product.projects) cell(parent,"a",project.label).href=project.url;
    if (product.more_projects) cell(parent,"a","More on record").href=product.url;
  }
  function inspect(item) {
    selected = item;
    selectedKey = item?.key;
    choice.value = selectedKey || "";
    summary.replaceChildren();
    for (const f of intervals) {
      f.row.setAttribute("aria-selected",String(f===item));
      f.button.setAttribute("aria-pressed",String(f===item));
    }
    if (item) {
      cell(summary,"h2",item.label);
      cell(summary,"strong",coordinates(item));
      cell(summary,"p","Saved length · "+lengthText(item));
      cell(summary,"p",item.owner+" · "+item.date);
      cell(summary,"a","Open saved record →").href=item.url;
      projectLinks(summary,item);
    } else {
      cell(summary,"p","Select a saved interval to review its details.");
    }
    updateAddress();
    redraw();
  }
  choice.onchange=()=>inspect(intervals.find(f=>f.key===choice.value));
  if (toggle) toggle.onchange=()=>{updateAddress(); redraw();};
  function cancel() {
    clearTimeout(timer);
    request?.abort();
    request = null;
    status.textContent = "";
    count.textContent = "";
    body.replaceChildren();
    pages.hidden = true;
    selected = null;
    intervals = [];
    choice.replaceChildren();
    summary.replaceChildren();
    $("product-review").hidden = true;
    redraw();
  }
  function show(result) {
    page = result.page;
    pagesTotal = result.pages;
    count.textContent = result.count ? result.count+" total · page "+page+" of "+result.pages : "";
    prev.disabled = page===1;
    next.disabled = page===result.pages;
    pages.hidden = result.pages<=1;
    status.textContent = result.count ? "" : input.value.trim() ? "No saved names match this filter." :
      "No accessible saved products for this identifier.";
    cell(choice,"option","Choose a record…").value="";
    for (const product of result.rows) {
      const row = cell(body,"tr");
      cell(cell(row,"td"),"a",product.label).href=product.url;
      if (toggle && product.interval) {
        const button = cell(cell(row,"td"),"button",coordinates(product.interval));
        const item = {...product,...product.interval,row,button,type:"saved_product"};
        intervals.push(item);
        button.onclick=()=>inspect(item);
        cell(choice,"option",item.label+" · "+item.start+"–"+item.end).value=item.key;
      } else if (toggle) cell(row,"td","Outside current bounds");
      cell(row,"td",lengthText(product));
      cell(row,"td",product.owner);
      cell(row,"td",product.date);
      const links = cell(row,"td",product.projects.length ? "" : "—");
      projectLinks(links,product);
    }
    $("product-review").hidden = !intervals.length;
    if (toggle) toggle.disabled = !intervals.length;
    inspect(intervals.find(f=>f.key===selectedKey));
  }
  async function load() {
    if (!data.products || $("saved-products").hidden) return;
    cancel();
    const active = new AbortController();
    request = active;
    const params = new URLSearchParams({record:data.number,revision:data.revision,
      page,q:input.value,order:order.value});
    status.textContent = "Loading saved records…";
    try {
      const response = await fetch(data.products+"?"+params,{signal:active.signal,cache:"no-store"});
      if (!response.ok) throw Error();
      const result = await response.json();
      if (active.signal.aborted) return;
      show(result);
    } catch {
      if (!active.signal.aborted) status.textContent = "Records unavailable. Reload to check the file and permissions.";
    }
  }
  function browse(number,delay=0) {
    cancel();
    selectedKey=null;
    page=number;
    updateAddress();
    body.closest(".os-scroll").scrollTop=0;
    timer=setTimeout(load,delay);
  }
  input.oninput=()=>browse(1,180);
  order.onchange=()=>browse(1);
  prev.onclick=()=>browse(page-1);
  next.onclick=()=>browse(page+1);
  return {
    cancel, load,
    get mapView() {
      if (!toggle?.checked || !intervals.length) return null;
      return {first:1,last:data.length,chosen:selected,current:selected,features:intervals,
        locationText:coordinates,select:(_a,_b,f)=>inspect(f),
        historical:(input.value.trim() ? "Filtered" : "Saved")+" intervals · page "+page+"/"+pagesTotal};
    },
    restore(params) {
      selectedKey=params.get("product");
      if (toggle) toggle.checked=params.get("productsMap")!=="off";
      input.value=(params.get("productsQ") || "").slice(0,100);
      order.value=params.get("productsOrder")==="name" ? "name" : "recent";
      const index=Number(params.get("productsPage"));
      page=Number.isSafeInteger(index) && index>0 ? index : 1;
    },
    params() {
      return {product:selectedKey,productsMap:toggle && !toggle.checked ? "off" : null,
        productsQ:input.value,productsOrder:order.value==="name" ? "name" : null,
        productsPage:page>1 ? page : null};
    }
  };
}
