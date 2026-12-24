/* One bounded sequence window per viewer. Discard responses after navigation. */
function createRecordSequence(data, cell, select) {
  "use strict";
  const $ = id => document.getElementById(id);
  const {clamp} = RecordMapLayout;
  const n = data.length || 1;
  let controller, generation = 0;
  function cancel() {
    generation++;
    controller?.abort();
    $("view-message").textContent="";
  }
  let latestWindow = {start:1, text:data.initial};
  async function render({tab, first, last, pageStart, intervals}) {
    cancel();
    const id = generation;
    const sites = tab === "restrictions";
    const bases = $("bases");
    const rows = $("sites");
    const a = last-first+1 <= 600 ? first : clamp(pageStart, first, last);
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

  return {render, cancel};
}
