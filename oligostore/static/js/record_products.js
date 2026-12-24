/* Permission-scoped directory of stored records, loaded only while visible. */
function createRecordProducts(data, cell, updateAddress) {
  "use strict";
  const $ = id=>document.getElementById(id);
  const input = $("products-query"), order = $("products-order");
  const body = $("products-rows"), status = $("products-status"), pages = $("products-pages");
  const prev = $("products-prev"), next = $("products-next"), count = $("products-count");
  let page = 1, timer, request;
  function cancel() {
    clearTimeout(timer);
    request?.abort();
    request = null;
    status.textContent = "";
    count.textContent = "";
    body.replaceChildren();
    pages.hidden = true;
  }
  function show(result) {
    page = result.page;
    count.textContent = result.count ? result.count+" total · page "+page+" of "+result.pages : "";
    prev.disabled = page===1;
    next.disabled = page===result.pages;
    pages.hidden = result.pages<=1;
    status.textContent = result.count ? "" : input.value.trim() ? "No saved names match this filter." :
      "No accessible saved products for this identifier.";
    for (const product of result.rows) {
      const row = cell(body,"tr");
      cell(cell(row,"td"),"a",product.label).href=product.url;
      cell(row,"td",product.length ? product.length.toLocaleString()+" bp" : "—");
      cell(row,"td",product.owner);
      cell(row,"td",product.date);
      const links = cell(row,"td",product.projects.length ? "" : "—");
      for (const project of product.projects) cell(links,"a",project.label).href=project.url;
      if (product.more_projects) cell(links,"a","More on record").href=product.url;
    }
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
    restore(params) {
      input.value=(params.get("productsQ") || "").slice(0,100);
      order.value=params.get("productsOrder")==="name" ? "name" : "recent";
      const index=Number(params.get("productsPage"));
      page=Number.isSafeInteger(index) && index>0 ? index : 1;
    },
    params() {
      return {productsQ:input.value,productsOrder:order.value==="name" ? "name" : null,
        productsPage:page>1 ? page : null};
    }
  };
}
