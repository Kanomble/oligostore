/* Display only the rows already returned for this linear window. */
const RecordWindowReport = (() => {
  "use strict";
  const pageSize = 25;
  const byName = new Intl.Collator("en",{numeric:true, sensitivity:"base"});
  function rowsForPage(rows, query, order, requested) {
    const term = query.trim().toLowerCase();
    const matches = rows.filter(row => row.enzyme.toLowerCase().includes(term));
    if (order === "position") matches.sort((a,b)=>a.start-b.start || a.end-b.end);
    if (order === "name" || order === "reverse") {
      const sign = order === "name" ? 1 : -1;
      matches.sort((a,b)=>sign * byName.compare(a.enzyme,b.enzyme));
    }
    const last = Math.max(0,Math.ceil(matches.length/pageSize)-1);
    const page = Number.isSafeInteger(requested) ? Math.min(last,Math.max(0,requested)) : 0;
    const offset = page*pageSize;
    return {page,last,offset,total:matches.length,rows:matches.slice(offset,offset+pageSize)};
  }

  function create(cell, select, updateAddress, redraw) {
    const $ = id=>document.getElementById(id);
    const query = $("report-query"), order = $("report-order"), body = $("sites");
    const count = $("report-count"), status = $("report-status");
    const visible = $("report-visible");
    let page = 0, rows = [], windowKey = null, ready = false, picked = null;
    let bounds, displayed = null;

    function clear(message) {
      body.replaceChildren();
      $("report-pages").hidden = true;
      count.textContent = "";
      status.textContent = message;
      rows = [];
      picked = null;
      displayed = null;
      ready = false;
    }
    function choose(item) {
      if (!ready || !displayed.rows.includes(item)) return;
      picked = item;
      select(item.start,item.end);
    }
    function inspect(item) {
      choose(item);
      const active = body.querySelector('[aria-selected="true"]');
      if (active) {
        const scroll = body.closest(".os-scroll");
        scroll.scrollTop += active.getBoundingClientRect().top - scroll.getBoundingClientRect().top -
          (scroll.clientHeight-active.offsetHeight)/2;
      }
    }
    function draw() {
      if (!ready) return;
      const view = rowsForPage(rows,query.value,order.value,page);
      displayed = view;
      if (!view.rows.includes(picked)) picked=null;
      page = view.page;
      const focus = body.contains(document.activeElement);
      body.replaceChildren();
      for (const item of view.rows) {
        const row = cell(body,"tr");
        const selected = picked===item;
        row.setAttribute("aria-selected",String(selected));
        cell(row,"td",item.enzyme);
        const button = cell(cell(row,"td"),"button",item.start+"–"+item.end);
        button.setAttribute("aria-label",item.enzyme+" · select reported interval "+item.start+" to "+item.end);
        button.onclick = () => choose(item);
        if (selected && focus) button.focus({preventScroll:true});
      }
      const end = view.offset + view.rows.length;
      count.textContent = view.total ? (view.offset+1)+"–"+end+" of "+view.total+" rows" : "";
      status.textContent = !rows.length ? "No rows returned. The window may be empty or the report unavailable." :
        !view.total ? "No reported names match this filter." : "";
      $("report-pages").hidden = view.last===0;
      $("report-prev").disabled = page===0;
      $("report-next").disabled = page===view.last;
    }
    function browse(target) {
      page = target;
      draw();
      body.closest(".os-scroll").scrollTop = 0;
      updateAddress();
      redraw();
    }
    if (visible) visible.onchange = () => { updateAddress(); redraw(); };
    query.oninput = order.onchange = ()=>browse(0);
    $("report-prev").onclick = ()=>browse(page-1);
    $("report-next").onclick = ()=>browse(page+1);
    $("report-clear").onclick = ()=>{
      query.value = "";
      order.value = "original";
      browse(0);
      query.focus();
    };
    return {
      restore(params) {
        if (visible) visible.checked = params.get("reportLayer")!=="off";
        query.value = (params.get("reportQ") || "").slice(0,100);
        order.value = params.get("reportOrder") || "original";
        if (!order.value) order.value = "original";
        page = Number(params.get("reportPage"));
        windowKey = null;
        clear("");
      },
      params() {
        return {reportQ:query.value,reportOrder:order.value==="original" ? null : order.value,
          reportPage:page || null,reportLayer:visible && !visible.checked ? "off" : null};
      },
      leave() {
        windowKey = null;
        clear("");
      },
      begin(key, a, b, available, selection) {
        $("report-scope").textContent = available ? "Window "+a.toLocaleString()+"–"+b.toLocaleString() : "Unavailable";
        if (key===windowKey && ready) {
          if (picked && (selection.key || picked.start!==selection.start || picked.end!==selection.end)) picked=null;
          draw();
          return false;
        }
        if (windowKey!==null && key!==windowKey) page=0;
        windowKey=key;
        bounds={start:a,end:b};
        clear(available ? "Loading reported rows…" : "Sequence unavailable for this record.");
        return available;
      },
      show(items, n) {
        if (!Array.isArray(items) || !items.every(r=>r && typeof r.enzyme==="string" &&
          Number.isInteger(r.start) && Number.isInteger(r.end) && r.start>=1 && r.start<=r.end && r.end<=n)) {
          throw Error("Invalid window response");
        }
        rows = items.map(({enzyme,start,end})=>({enzyme,start,end}));
        ready = true;
        draw();
        redraw();
      },
      fail() {
        clear("Report unavailable. Reload to check the file revision and access.");
        redraw();
      },
      get overlay() {
        if (!visible?.checked || !ready || !displayed.rows.length) return null;
        return {bounds,rows:displayed.rows,selected:picked,inspect,page:page+1,pages:displayed.last+1,
          filtered:!!query.value.trim()};
      },
      get selected() { return picked; }
    };
  }
  return {create, rowsForPage};
})();
if (typeof module !== "undefined") module.exports = RecordWindowReport;
