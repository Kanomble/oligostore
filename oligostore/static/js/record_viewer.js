(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const data = JSON.parse($("record-data").textContent);
  const n = data.length || 1;
  const tabs = [...document.querySelectorAll("[data-tab]")];
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  const color = f => f.color || ({primer_bind: "#944baf", CDS: "#0e8079", gene: "#3363b1",
    promoter: "#b05a21", source: "#788ca3"}[f.type] || "#5467bb");
  const parts = f => f.parts || (f.start <= f.end ? [[f.start, f.end, f.strand]] :
    [[f.start, n, f.strand], [1, f.end, f.strand]]);
  const locationText = f => parts(f).map(([a,b,s]) => a + "–" + b + (s === -1 ? " ←" : s === 1 ? " →" : "")).join(", ");
  let tab, chosen, first, last, start, end, page, pageStart, generation = 0;
  let hidden = new Set();
  const enabled = f => !hidden.has(f.type) && (tab !== "primers" || f.binding);
  const current = () => chosen || {start, end};
  const form = $("annotation-form");
  const range = $("select-range").elements;
  const map = $("record-map");
  const svg = (tag, attrs, text) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attrs).forEach(([key,value]) => node.setAttribute(key, value));
    if (text !== undefined) node.textContent = text;
    map.append(node);
    return node;
  };
  function address(push = false) {
    const url = new URL(window.location);
    const p = url.searchParams;
    for (const [k,v] of Object.entries({tab, first, last, start, end, pageStart, page,
        feature: chosen?.key, q: $("feature-filter").value, origin: $("origin").value,
        sort: $("feature-sort").value, hide: JSON.stringify([...hidden])})) {
      if (v === "" || v == null || v === "[]") p.delete(k);
      else p.set(k, v);
    }
    history[push ? "pushState" : "replaceState"](null, "", url);
  }
  function restore() {
    const p = new URLSearchParams(location.search);
    const number = (key, fallback) => clamp(parseInt(p.get(key),10) || fallback, 1, n);
    tab = tabs.find(b => b.dataset.tab === p.get("tab"))?.dataset.tab || "overview";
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
    start = a; end = b; chosen = f;
    if (start < first || end > last || start > end) { first = 1; last = n; }
    if (tab !== "restrictions") pageStart = Math.max(first, a - 15);
    if (form && !form.hidden) {
      if (form.elements.feature.value) form.hidden = true;
      else { form.elements.start.value = a; form.elements.end.value = b; }
    }
    if (f && !data.pages) page = Math.max(0,Math.floor(filtered().indexOf(f) / 30));
    address();
    if (data.pages && f && !f.origin) refreshFeatures({focus:true});
    else render();
  }
  const span = () => last - first + 1;
  function move(width, left) {
    width = clamp(Math.round(width),1,n);
    first = clamp(Math.round(left),1,n-width+1);
    last = first + width - 1;
    pageStart = first;
    address(); refreshFeatures();
  }
  const circle = () => data.circular && span() === n;
  const x = pos => 50 + (pos - first) * 660 / span();
  function point(position,r) {
    const angle = 2 * Math.PI * (position - 1) / n;
    return [380 + r * Math.sin(angle), 182 - r * Math.cos(angle)];
  }
  function path(a,b,lane) {
    if (!circle()) return "M" + x(a) + " " + (63 + lane * 24) + "H" + x(b+1);
    const r = 133 - lane * 13;
    const endpoint = b + 1 - (b-a+1 === n ? 0.0001 : 0);
    return "M" + point(a,r) + "A" + r + " " + r + " 0 " + (b-a+1 > n/2 ? 1 : 0) + " 1 " + point(endpoint,r);
  }
  function drawMap() {
    map.replaceChildren();
    const round = circle();
    map.setAttribute("viewBox",round ? "0 0 760 366" : "0 0 760 235");
    svg("path",{d:path(first,last,0),fill:"none",stroke:"#b6c8d6","stroke-width":5});
    for (let i=0; i <= Math.min(5,span()-1); i++) {
      const pos = first + Math.round((span()-1)*i/Math.min(5,span()-1 || 1));
      if (round && pos === n && n > 1) continue;
      const [tx,ty] = round ? point(pos,159) : [x(pos),30];
      svg("text",{x:tx,y:ty+4,"text-anchor":"middle"},pos.toLocaleString());
    }
    if (round) svg("text",{x:380,y:187,"text-anchor":"middle","font-weight":700},n.toLocaleString()+" bp");
    for (const [a,b] of parts(current())) {
      if (a<=last && b>=first) svg("path",{d:path(Math.max(a,first),Math.min(last,b),0),
        stroke:"#30c6a9","stroke-width":14,fill:"none",opacity:.78});
    }
    const lanes = Array(6).fill(-1);
    const labels = [[],[]];
    const visible = (data.mapFeatures || data.features).filter(enabled).sort((a,b) => a.start-b.start);
    if (chosen && enabled(chosen)) visible.unshift(chosen);
    const seen = new Set();
    let omitted = data.omitted || 0;
    for (const f of visible) {
      if (seen.has(f.key)) continue;
      seen.add(f.key);
      for (let [a,b,strand] of parts(f)) {
        if (b < first || a > last) continue;
        a = Math.max(a,first); b = Math.min(b,last);
        const lane = lanes.findIndex(stop => stop < a);
        if (lane < 0 || map.childElementCount > 420) { omitted++; continue; }
        lanes[lane] = b + span()/160;
        const level = lane+1;
        const node = svg("path",{d:path(a,b,level),stroke:color(f),"stroke-width":chosen === f ? 11 : 8,
          "stroke-linecap":"round",fill:"none",class:"map-target",role:"button",tabindex:0,
          "data-feature":f.key,"aria-label":f.label + " " + locationText(f)});
        const title = document.createElementNS(map.namespaceURI,"title");
        title.textContent = f.label + " · " + locationText(f);
        node.append(title);
        node.onclick = () => select(f.start,f.end,f);
        node.onkeydown = e => { if (["Enter"," "].includes(e.key)) { e.preventDefault(); node.onclick(); } };
        if (strand) {
          const pos = strand < 0 ? a : b+1;
          const [px,py] = round ? point(pos,133-level*13) : [x(pos),63+level*24];
          const angle = (round ? 360*(pos-1)/n : 0) + (strand < 0 ? 180 : 0);
          svg("path",{d:"M-7 -7L4 0L-7 7Z",fill:color(f),transform:"translate("+px+" "+py+") rotate("+angle+")","pointer-events":"none"});
        }
        const label = f.label.length > 19 ? f.label.slice(0,18)+"…" : f.label;
        if (round) {
          const [mx,my] = point((a+b)/2,133-level*13);
          const side = mx>380 ? 1 : 0;
          labels[side].push({mx,my,label});
        } else if (x(b+1)-x(a)>label.length*8+12) {
          const t = svg("text",{x:x(a)+7,y:57+level*24,"pointer-events":"none"},label);
          t.style.fontSize="11px";
        }
      }
    }
    labels.forEach((items,side) => {
      let previous=0;
      items.sort((a,b)=>a.my-b.my);
      for (const {mx,my,label} of items) {
        const ly=Math.max(my,previous+19);
        if (ly>340) break;
        previous=ly;
        svg("path",{d:"M"+mx+" "+my+"L"+(side?570:190)+" "+ly,stroke:"#a2b3c5","pointer-events":"none"});
        svg("text",{x:side?580:180,y:ly+4,"text-anchor":side?"start":"end"},label);
      }
    });
    if (omitted) svg("text",{x:14,y:round?361:230},"+"+omitted+" segments · zoom in or filter");
  }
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
    }
    $("feature-count").textContent=total ? (page*30+1)+"–"+Math.min(page*30+30,total)+" of "+total : "No matching annotations";
    $("less").disabled=page===0;
    $("more").disabled=page*30+30>=total;
  }
  let featureRequest, filterTimer;
  async function refreshFeatures({focus=false, restoreState=false}={}) {
    if (!data.pages) return restoreState ? restore() : render();
    clearTimeout(filterTimer);
    featureRequest?.abort();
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
    }
  }
  let controller;
  let latestWindow = {start:1, text:data.initial};
  async function sequence() {
    const id = ++generation;
    controller?.abort();
    const sites = tab === "restrictions";
    const bases = $("bases");
    const rows = $("sites");
    const a = span() <= 600 ? first : clamp(pageStart, first, last);
    const b = Math.min(a + 599,last);
    $("back-page").disabled = a===first;
    $("forward-page").disabled = b===last;
    $("sequence-range").textContent = a+"–"+b;
    bases.replaceChildren(); rows.replaceChildren();
    if (!data.available || (!sites && $("sequence-panel").hidden)) return;
    if (sites) $("viewport").textContent = a+"–"+b+" of "+n;
    let text = b<=data.initial.length ? data.initial.slice(a-1,b) : "";
    if (!text && latestWindow.start<=a && latestWindow.start+latestWindow.text.length>b) {
      text=latestWindow.text.slice(a-latestWindow.start,b-latestWindow.start+1);
    }
    if (!text || sites) {
      controller = new AbortController();
      const rangeEnd = sites ? b : Math.min(a+data.window-1,n);
      const p = new URLSearchParams({record:data.number, revision:data.revision,start:a,end:rangeEnd,sites:sites?1:0});
      $("view-message").textContent = "Loading window…";
      try {
        const response = await fetch(data.region+"?"+p,{signal:controller.signal});
        const result = await response.json();
        if (id !== generation) return;
        if (!response.ok) throw Error(result.error);
        $("view-message").textContent="";
        if (sites) {
          if (!result.sites.length) cell(cell(rows,"tr"),"td","No sites reported for this window.");
          result.sites.forEach(site => {
            const row = cell(rows,"tr");
            cell(row,"td",site.enzyme);
            cell(cell(row,"td"),"button",site.start+"–"+site.end).onclick=() => select(site.start,site.end);
          });
          return;
        }
        latestWindow={start:a,text:result.sequence};
        text=result.sequence.slice(0,b-a+1);
      } catch (error) {
        if (id===generation) $("view-message").textContent="Window unavailable. Reload to check the file and permissions.";
        return;
      }
    }
    const intervals = parts(current());
    bases.scrollTop=0;
    for (let offset=0;offset<text.length;offset+=60) {
      const row = cell(bases,"div");
      const pos = a+offset;
      cell(row,"b",pos);
      const line = text.slice(offset,offset+60);
      let i=0;
      const marked = k => intervals.some(([l,r]) => l<=pos+k && pos+k<=r);
      while (i<line.length) {
        let j=i+1;
        const mark=marked(i);
        while(j<line.length && marked(j)===mark) j++;
        const run=cell(row,mark?"mark":"span",line.slice(i,j));
        run.dataset.base=pos+i;
        i=j;
      }
    }
    const match = bases.querySelector("mark");
    if (match) bases.scrollTop = Math.max(0, match.getBoundingClientRect().top - bases.getBoundingClientRect().top - 55);
  }
  function render() {
    $("view-message").textContent="";
    tabs.forEach(b => b.setAttribute("aria-pressed",String(tab===b.dataset.tab)));
    document.querySelectorAll("[data-views]").forEach(node => {
      node.hidden=!node.dataset.views.split(" ").includes(tab);
    });
    range.start.value=start; range.end.value=end;
    $("selected-label").textContent=chosen?.label || "Region";
    $("feature-info").textContent = chosen ?
      [chosen.origin+" · "+chosen.type,locationText(chosen),chosen.description,chosen.notes].filter(Boolean).join("\n") :
      (start<=end ? end-start+1 : n-start+1+end)+" bp selected";
    $("feature-link").hidden=!chosen?.url;
    if (chosen?.url) $("feature-link").href=chosen.url;
    if (form) $("edit-feature").hidden=!chosen?.editable;
    $("viewport").textContent=first+"–"+last+" of "+n + (data.circular && !circle() ? " · linear detail" : "");
    $("zoom-in").disabled=span()===1;
    $("zoom-out").disabled=span()===n;
    $("previous").disabled=tab==="restrictions"?pageStart<=1:first===1;
    $("next").disabled=tab==="restrictions"?pageStart+599>=n:last===n;
    const legend=$("map-legend");
    legend.replaceChildren();
    for (const type of data.categories || new Set(data.features.map(f=>f.type))) {
      const label=cell(legend,"label");
      const check=cell(label,"input");
      check.type="checkbox"; check.checked=!hidden.has(type);
      label.append(" "+type);
      check.onchange=() => {
        if (check.checked) hidden.delete(type); else hidden.add(type);
        page=0; address(); refreshFeatures();
      };
    }
    if (!$("map-panel").hidden) drawMap();
    table(); sequence();
  }
  tabs.forEach(b => b.onclick=() => {
    tab=b.dataset.tab;
    if (tab==="primers") { $("origin").value=""; $("feature-filter").value=""; }
    page=0; address(true); refreshFeatures();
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
      if (!data.pages) return table();
      clearTimeout(filterTimer);
      featureRequest?.abort();
      filterTimer=setTimeout(refreshFeatures,id==="feature-filter"?180:0);
    };
  }
  function coordinate(e) {
    const p = new DOMPoint(e.clientX,e.clientY).matrixTransform(map.getScreenCTM().inverse());
    const turn=Math.atan2(p.x-380,182-p.y)/(2*Math.PI);
    return circle() ? clamp(1+Math.floor(((turn+1)%1)*n),1,n) :
      clamp(first+Math.floor((p.x-50)*span()/660),first,last);
  }
  let anchor;
  map.onpointerdown=e=>{
    if (e.target.closest(".map-target")) return;
    anchor=coordinate(e); map.setPointerCapture(e.pointerId);
  };
  map.onpointercancel=()=>{anchor=null;};
  map.onpointerup=e=>{
    if (anchor==null) return;
    const pos=coordinate(e);
    if (circle()) select(anchor,pos); else select(Math.min(anchor,pos),Math.max(anchor,pos));
    anchor=null;
  };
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
