(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const data = JSON.parse($("record-data").textContent);
  const n = data.length || 1;
  const tabs = [...document.querySelectorAll("[data-tab]")];
  const {clamp, mod} = RecordMapLayout;
  const {color} = RecordMap;
  const parts = f => RecordMapLayout.parts(f,n);
  const locationText = f => parts(f).map(([a,b,s]) => a + "–" + b + (s === -1 ? " ←" : s === 1 ? " →" : "")).join(", ");
  // This controller owns record state. Renderers receive a snapshot and selection callbacks.
  let rotation = 0, expanded = false;
  let tab, chosen, first, last, start, end, page, pageStart;
  let hidden = new Set();
  const enabled = f => !hidden.has(f.type) && (tab !== "primers" || f.binding);
  const current = () => chosen || {start, end};
  const form = $("annotation-form");
  const range = $("select-range").elements;
  const map = $("record-map");
  const report = RecordWindowReport.create(cell,select,address,()=>{
    if (tab==="restrictions") {
      updateReportInspector();
      drawMap();
    }
  });
  const defaultMapLabel = map.getAttribute("aria-label");
  const products = createRecordProducts(data,cell,address,()=>{
    if (tab==="products" && expanded && !products.mapView) setExpanded(false);
    else if (tab==="products") drawMap();
    else if (map.classList.contains("historical")) map.replaceChildren();
  });
  function address(push = false) {
    const url = new URL(window.location);
    const p = url.searchParams;
    for (const [k,v] of Object.entries({tab, first, last, start, end, pageStart, page, ...report.params(), ...products.params(),
        rotation: rotation || null, feature: chosen?.key, q: $("feature-filter").value, origin: $("origin").value,
        sort: $("feature-sort").value, hide: JSON.stringify([...hidden])})) {
      if (v === "" || v == null || v === "[]") p.delete(k);
      else p.set(k, v);
    }
    history[push ? "pushState" : "replaceState"](null, "", url);
  }
  function restore() {
    const p = new URLSearchParams(location.search);
    report.restore(p);
    products.restore(p);
    const number = (key, fallback) => clamp(parseInt(p.get(key),10) || fallback, 1, n);
    tab = tabs.find(b => b.dataset.tab === p.get("tab"))?.dataset.tab || (data.circular ? "map" : "overview");
    const degrees = Number(p.get("rotation"));
    rotation = Number.isSafeInteger(degrees) ? mod(degrees,360) : 0;
    chosen = data.selected || data.features.find(f => f.key === p.get("feature"));
    start = chosen?.start || number("start",1);
    end = chosen?.end || number("end",Math.min(n, 30));
    first = number("first",1);
    last = Math.max(first,number("last", n));
    pageStart = number("pageStart", chosen ? Math.max(first, chosen.start-15) : first);
    page = Math.max(0,parseInt(p.get("page"),10) || 0);
    $("feature-filter").value = p.get("q") || "";
    $("origin").value = p.get("origin") || "";
    $("feature-sort").value = p.get("sort") || "start";
    try { hidden = new Set(JSON.parse(p.get("hide") || "[]")); } catch { hidden = new Set(); }
    if (data.pages) page=data.page;
    else if (chosen && !p.has("page")) page = Math.max(0, Math.floor(filtered().indexOf(chosen)/30));
    if (form) form.hidden = true;
    render();
  }
  function select(a,b,f = null) {
    if (a > b && !data.circular) {
      $("view-message").textContent = "The end must follow the start on a linear record.";
      return;
    }
    const refit = span()!==n && (a < first || b > last || a > b);
    start = a; end = b; chosen = f;
    if (refit) { first = 1; last = n; }
    if (tab !== "restrictions") pageStart = Math.max(first, a - 15);
    if (form && !form.hidden) {
      if (form.elements.feature.value) form.hidden = true;
      else { form.elements.start.value = a; form.elements.end.value = b; }
    }
    if (f && !data.pages) page = Math.max(0,Math.floor(filtered().indexOf(f) / 30));
    address();
    const needsPage = data.pages && f && (!f.origin || !data.mapFeatures.some(row=>row.key===f.key));
    if (data.pages && (refit || needsPage || featureRequest || filterTimer)) refreshFeatures({focus:!!f});
    else render();
  }
  const span = () => last - first + 1;
  function move(width, left) {
    width = clamp(Math.round(width),1,n);
    first = clamp(Math.round(left),1,n-width+1);
    last = first + width - 1;
    pageStart = first<=start && start<=last ? Math.max(first,start-15) : first;
    address(); refreshFeatures();
  }
  const circle = () => data.circular && span() === n;
  function size(start,end) {
    return start<=end ? end-start+1 : n-start+1+end;
  }
  function preview(a,b) {
    if (a == null) {
      $("viewport").textContent=first.toLocaleString()+"–"+last.toLocaleString()+" of "+n.toLocaleString();
      return;
    }
    $("viewport").textContent=a+"–"+b+" · "+size(a,b).toLocaleString()+" bp";
  }
  let plottedWidth = 0, redraw;
  function annotationMapView() {
    const visible = data.pages ? data.mapFeatures : filtered();
    const features = visible.filter(f=>f.key!==chosen?.key);
    if (chosen && enabled(chosen) && visible.some(f=>f.key===chosen.key)) features.unshift(chosen);
    const overlay = tab==="restrictions" ? report.overlay : null;
    return {first,last,chosen,overlay,parts,locationText,features,current:current(),select,preview};
  }
  function drawMap() {
    cancelAnimationFrame(redraw);
    const saved = tab==="products" && products.mapView;
    if (tab==="products") $("range-tools").hidden = $("map-panel").hidden = !saved;
    map.classList.toggle("historical",!!saved);
    map.setAttribute("aria-label",saved ? "Saved intervals on the current scale. Source revision unverified." : defaultMapLabel);
    if ($("map-panel").hidden) {
      map.replaceChildren();
      $("detail-map").replaceChildren();
      return;
    }
    plottedWidth = map.clientWidth;
    const view = {n, name:$("record-name").textContent, rotation, expanded, ...(saved || annotationMapView())};
    const plot = RecordMap.draw(map,view,data.circular);
    const detail = $("map-detail");
    detail.hidden = !!saved || !data.circular || circle();
    if (!detail.hidden) RecordMap.draw($("detail-map"),view,false);
    const omitted = (saved ? 0 : data.omitted || 0)+plot.omitted;
    $("map-coverage").textContent = [
      plot.grouped ? "Select a grouped diamond again to review the next row" : "",
      omitted ? omitted+(saved ? " omitted · select from the list to show" : " omitted · filter or zoom") : "",
      plot.hidden ? plot.hidden+" labels hidden" : "",
      !detail.hidden && data.pages ? "Annotations in detail range only" : "",
    ].filter(Boolean).join(" · ");
    if (data.circular) $("reset-rotation").textContent=rotation+"°";
  }
  new ResizeObserver(() => {
    // Plot height changes when a layer appears. Rebuilding in that case
    // would replace the focused or pressed marker on the following frame.
    if ($("map-panel").hidden || map.clientWidth===plottedWidth) return;
    cancelAnimationFrame(redraw);
    redraw = requestAnimationFrame(()=>{
      if (map.clientWidth!==plottedWidth) drawMap();
    });
  }).observe($("map-panel"));
  function filtered() {
    const q = $("feature-filter").value.toLowerCase();
    const origin = $("origin").value;
    const key = $("feature-sort").value;
    return data.features.filter(f => enabled(f) && (!origin || f.origin === origin) &&
      [f.label,f.description,f.notes,f.type].join(" ").toLowerCase().includes(q))
      .sort((a,b) => typeof a[key] === "number" ? a[key]-b[key] : String(a[key]).localeCompare(String(b[key])));
  }
  function cell(parent,tag,value) {
    const node = document.createElement(tag);
    if (value != null) node.textContent=value;
    parent.append(node);
    return node;
  }
  function table() {
    const body = $("feature-rows");
    body.replaceChildren();
    const rows = data.pages ? data.features : filtered();
    const total = data.pages ? data.count : rows.length;
    page = clamp(page,0,Math.max(0,Math.ceil(total/30)-1));
    for (const f of data.pages ? rows : rows.slice(page*30,page*30+30)) {
      const row = cell(body,"tr");
      row.setAttribute("aria-selected",String(chosen?.key===f.key));
      const name = cell(row,"td");
      cell(name,"i").style.backgroundColor=color(f);
      const button = cell(name,"button",f.label);
      button.onclick=() => select(f.start,f.end,f);
      for (const value of [f.type,locationText(f),f.origin]) cell(row,"td",value);
      if (f.recorded) cell(row.lastElementChild,"time",f.recorded).dateTime=f.recorded;
    }
    $("feature-count").textContent=total ? (page*30+1)+"–"+Math.min(page*30+30,total)+" of "+total : "No matching annotations";
    $("less").disabled=page===0;
    $("more").disabled=page*30+30>=total;
  }
  let featureRequest, filterTimer;
  async function refreshFeatures({focus=false, restoreState=false}={}) {
    products.cancel();
    if (!data.pages) return restoreState ? restore() : render();
    clearTimeout(filterTimer);
    filterTimer=null;
    featureRequest?.abort();
    sequenceView.cancel();
    if (tab!=="restrictions" || restoreState) {
      report.leave();
      if (map.querySelector(".report-window")) map.replaceChildren();
    }
    if (tab==="products" && !restoreState) {
      featureRequest=null;
      $("annotation-message").textContent="";
      return render();
    }
    const request = new AbortController();
    featureRequest=request;
    const params=new URLSearchParams(location.search);
    params.set("revision",data.revision);
    params.set("record",data.number);
    if (focus) params.delete("page");
    const message=$("annotation-message");
    message.textContent="Loading annotations…";
    try {
      const response=await fetch(data.pages+"?"+params,{signal:request.signal});
      if (!response.ok) throw Error();
      const result=await response.json();
      if (request.signal.aborted) return;
      Object.assign(data,result);
      message.textContent="";
      if (restoreState) return restore();
      page=data.page;
      chosen=data.selected;
      render();
      address();
    } catch {
      if (!request.signal.aborted) message.textContent="Annotations unavailable. Reload to check the file and permissions.";
    } finally {
      if (request===featureRequest) featureRequest=null;
    }
  }
  const sequenceView = createRecordSequence(data,cell,report);
  function sequence() {
    sequenceView.render({tab,first,last,pageStart,intervals:parts(current()),selection:current()});
    if (tab==="restrictions") updateReportInspector();
  }
  function updateReportInspector() {
    if (chosen) return;
    const item = report.selected;
    $("selected-label").textContent=item ? item.enzyme : "Region";
    $("feature-info").textContent=item ? "Reported interval · "+start+"–"+end+" · window only" : "";
    $("selection-summary").style.setProperty("--accent",item ? "#ae315b" : "#087f78");
  }
  function render() {
    $("view-message").textContent="";
    tabs.forEach(b => b.setAttribute("aria-pressed",String(tab===b.dataset.tab)));
    document.querySelectorAll("[data-views]").forEach(node => {
      node.hidden=!node.dataset.views.split(" ").includes(tab);
    });
    if (tab==="products") {
      sequenceView.cancel();
      report.leave();
      drawMap();
      products.load();
      return;
    }
    range.start.value=start; range.end.value=end;
    $("selected-label").textContent=chosen?.label || "Region";
    if (!data.length) {
      for (const id of ["map-panel","sequence-panel","range-tools","select-range","selection-summary"])
        $(id).hidden=true;
    }
    const length = parts(current()).reduce((sum,[a,b])=>sum+b-a+1,0);
    $("selection-size").textContent = length.toLocaleString()+" bp selected"+(start>end?" · crosses origin":"");
    $("selection-summary").style.setProperty("--accent",chosen ? color(chosen) : "#087f78");
    $("jump-origin").hidden = !data.available || start<=end;
    $("feature-info").textContent = chosen ?
      [chosen.origin+" · "+chosen.type,locationText(chosen),
       chosen.recorded && "Recorded "+chosen.recorded+" · source revision unverified",
       chosen.description!==chosen.label && chosen.description,chosen.notes].filter(Boolean).join("\n") :
      "";
    $("feature-link").hidden=!chosen?.url;
    if (chosen?.url) $("feature-link").href=chosen.url;
    if (form) $("edit-feature").hidden=!chosen?.editable;
    preview();
    $("zoom-in").disabled=span()===1;
    $("zoom-out").disabled=span()===n;
    $("previous").disabled=tab==="restrictions"?pageStart<=1:first===1;
    $("next").disabled=tab==="restrictions"?pageStart+599>=n:last===n;
    const legend=$("map-legend");
    legend.replaceChildren();
    cell(legend,"strong","Layers");
    for (const type of data.categories || new Set(data.features.map(f=>f.type))) {
      const label=cell(legend,"label");
      const check=cell(label,"input");
      check.type="checkbox"; check.checked=!hidden.has(type);
      const sample=(data.mapFeatures || data.features).find(f=>f.type===type);
      check.style.accentColor = color(sample || {type});
      label.append(" "+type.replaceAll("_"," "));
      check.onchange=() => {
        if (check.checked) hidden.delete(type); else hidden.add(type);
        page=0; address(); refreshFeatures();
      };
    }
    table(); sequence();
    drawMap();
  }
  tabs.forEach(b => b.onclick=() => {
    tab=b.dataset.tab;
    if (expanded && !["map","overview","annotations","primers","restrictions"].includes(tab)) setExpanded(false);
    if (tab==="primers") { $("origin").value=""; $("feature-filter").value=""; }
    if (chosen && !data.pages) page=Math.max(0,Math.floor(filtered().indexOf(chosen)/30));
    else page=0;
    address(true); refreshFeatures({focus:!!chosen});
  });
  $("select-range").onsubmit=e=>{e.preventDefault();select(+range.start.value,+range.end.value);};
  $("zoom-in").onclick=()=>move(span()/2,clamp(start,first,last)-span()/4);
  $("zoom-out").onclick=()=>move(span()*2,first-span()/2);
  $("fit").onclick=()=>move(n,1);
  function pan(dir) {
    if (tab==="restrictions") {
      pageStart=clamp(pageStart+dir*600,1,n); first=1; last=n;
      render(); address();
    } else move(span(),first+dir*Math.ceil(span()/3));
  }
  $("previous").onclick=()=>pan(-1);
  $("next").onclick=()=>pan(1);
  for (const [id,delta] of [["back-page",-600],["forward-page",600]]) {
    $(id).onclick=()=>{pageStart=clamp(pageStart+delta,first,last);sequence();address();};
  }
  for (const [id,delta] of [["less",-1],["more",1]]) {
    $(id).onclick=()=>{page+=delta;address();if(data.pages) refreshFeatures(); else table();};
  }
  for (const id of ["feature-filter","origin","feature-sort"]) {
    $(id).oninput=()=>{
      page=0; address();
      if (!data.pages) { table(); drawMap(); return; }
      clearTimeout(filterTimer);
      featureRequest?.abort();
      filterTimer=setTimeout(refreshFeatures,id==="feature-filter"?180:0);
    };
  }
  function setExpanded(value) {
    expanded=value;
    $("viewer-grid").classList.toggle("map-focus",value);
    $("expand-map").setAttribute("aria-pressed",String(value));
    $("expand-map").querySelector("span").textContent=value ? "Exit focus" : "Focus";
    drawMap();
  }
  $("expand-map").onclick=()=>setExpanded(!expanded);
  document.addEventListener("keydown",event=>{
    if (event.key==="Escape" && expanded) setExpanded(false);
  });
  if (data.circular) {
    for (const [id,step] of [["rotate-left",-15],["rotate-right",15],["reset-rotation",0]]) {
      $(id).onclick=()=>{
        rotation=step ? mod(rotation+step,360) : 0;
        address();
        drawMap();
      };
    }
  }
  $("export-map").onclick=async()=>{
    try { await exportRecordMap(map); }
    catch { $("view-message").textContent="Map export failed. Try another browser."; }
  };
  function showBases(show) {
    $("bases").hidden=!show;
    $("toggle-bases").textContent=show ? "Collapse" : "Expand";
    $("toggle-bases").setAttribute("aria-expanded",String(show));
  }
  $("toggle-bases").onclick=()=>showBases($("bases").hidden);
  function jumpTo(pos) {
    showBases(true);
    pageStart=pos;
    const switching = $("sequence-panel").hidden;
    const refit = pos<first || pos>last;
    if (switching || refit) {
      if (switching) {
        tab="sequence";
        if (expanded) setExpanded(false);
      }
      if (refit) { first=1; last=n; }
      address(switching);
      refreshFeatures({focus:!!chosen});
      if (switching && data.pages) return;
    } else {
      address();
      sequence();
    }
    $("sequence-panel").scrollIntoView({block:"nearest"});
    $("bases").focus({preventScroll:true});
  }
  $("show-bases").onclick=()=>jumpTo(Math.max(1,start-15));
  $("jump-origin").onclick=()=>jumpTo(1);
  $("bases").onmouseup=()=>{
    const s=window.getSelection();
    const index=(node,off)=>Number(node?.parentElement?.dataset.base)+off;
    if (!s || s.isCollapsed || !$("bases").contains(s.anchorNode) || !$("bases").contains(s.focusNode)) return;
    const a=index(s.anchorNode,s.anchorOffset), b=index(s.focusNode,s.focusOffset);
    if (a && b && a!==b) select(Math.min(a,b),Math.max(a,b)-1);
  };
  if (form) {
    const fields=form.elements;
    function open(feature) {
      form.reset();
      form.hidden=false;
      form.querySelector("[role=alert]").textContent="";
      fields.feature.value=feature?.pk || "";
      fields.version.value=feature?.version || "";
      fields.start.value=start; fields.end.value=end;
      if (feature) {
        for (const key of ["label","color","category","strand","notes","description"]) fields[key].value=feature[key];
      }
      $("delete-feature").hidden=!feature;
      fields.label.focus();
    }
    $("new-feature").onclick=()=>open(null);
    $("edit-feature").onclick=()=>open(chosen);
    $("cancel-feature").onclick=()=>{form.hidden=true;};
    form.onsubmit=async e=>{
      e.preventDefault();
      if (form.dataset.busy) return;
      const body=new FormData(form);
      const removing=e.submitter?.value==="delete";
      if (removing && !confirm("Delete this local annotation? The original file will be kept.")) return;
      body.set("action",removing?"delete":fields.feature.value?"edit":"create");
      if (removing) body.set("confirm","yes");
      form.dataset.busy="1";
      try {
        const response=await fetch(form.action,{method:"POST",body});
        if (!response.headers.get("content-type")?.includes("application/json")) throw Error("Permission or session changed. Reload this record.");
        const result=await response.json();
        if (!response.ok) throw Error(result.error);
        const url=new URL(location.href);
        if (removing) url.searchParams.delete("feature");
        else url.searchParams.set("feature","f"+result.feature);
        url.searchParams.set("tab","annotations");
        for (const key of ["q","origin","page","hide","first","last","pageStart"]) url.searchParams.delete(key);
        location.replace(url);
      } catch (err) {
        form.querySelector("[role=alert]").textContent=err.message;
        delete form.dataset.busy;
      }
    };
  }
  window.addEventListener("popstate",()=>refreshFeatures({restoreState:true}));
  restore();
})();
