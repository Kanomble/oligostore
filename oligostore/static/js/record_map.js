/* SVG views share selection callbacks and styling, never sequence content. */
const RecordMap = (() => {
  "use strict";
  const {clamp, point, arc, arrow, angle, position, layout, ticks, labels} = RecordMapLayout;
  const colors = {primer_bind:"#873cb0", CDS:"#087f79", gene:"#3563ba", promoter:"#b05425",
    repeat_region:"#bc640f", misc_feature:"#7059ae", source:"#63768a", terminator:"#ae3869",
    saved_product:"#475ba5"};
  const color = f => f.color || colors[f.type] || "#407e9b";
  function add(parent, tag, attrs, text) {
    const node = document.createElementNS("http://www.w3.org/2000/svg",tag);
    for (const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
    if (text !== undefined) node.textContent = text;
    parent.append(node);
    return node;
  }
  const measure = document.createElement("canvas").getContext("2d");
  measure.font = "600 13px Arial";
  function fit(text, width) {
    let str = text.slice(0, 80);
    if (str.length === text.length && measure.measureText(str).width <= width) return str;
    while (str && measure.measureText(str+"…").width > width) str = str.slice(0,-1);
    return str + "…";
  }

  function target(parent, f, view, primary=true) {
    const desc = f.label + " · " + view.locationText(f);
    const group = add(parent,"g",{class:"map-target" + (view.chosen?.key===f.key ? " is-selected" : ""),
      ...(primary ? {role:"button",tabindex:0,[view.historical ? "data-product" : "data-feature"]:f.key,"aria-label":desc,
        "aria-pressed":view.chosen?.key===f.key} : {"aria-hidden":"true"})});
    add(group,"title",{},desc);
    group.onclick = () => view.select(f.start,f.end,f);
    group.onkeydown = e => {
      if (["Enter"," "].includes(e.key)) { e.preventDefault(); group.onclick(); }
    };
    return group;
  }

  function reportTarget(svg, info, primary=true) {
    const {index,description,active,activate} = info;
    const group = add(svg,"g",{class:"map-target report-target"+(active?" is-selected":""),
      ...(primary ? {role:"button",tabindex:0,"data-report":index,"aria-label":description,
        "aria-pressed":active} : {"aria-hidden":"true"})});
    add(group,"title",{},description);
    group.onclick = activate;
    group.onkeydown = event => {
      if (["Enter"," "].includes(event.key)) { event.preventDefault(); activate(); }
    };
    return group;
  }

  function reportTrack(svg, view, radius, sides, line, text, captionY) {
    const {overlay,n,rotation} = view;
    const {bounds,rows,selected,inspect,page,pages} = overlay;
    const ang = edge=>angle(edge,n,rotation);
    const ink = "#ae315b";
    const from = ang(bounds.start-1), to = ang(bounds.end);
    line(svg,radius,from,to,{class:"report-window",stroke:"#f5c7d6","stroke-width":9});
    for (const row of rows) {
      line(svg,radius,ang(row.start-1),ang(row.end),{class:"report-interval",
        stroke:row===selected ? "#6d1438" : ink,"stroke-width":5});
    }
    // Keep scope in the SVG so it is included in the exported image.
    text(0,captionY,"report-caption",(overlay.filtered ? "Filtered intervals" : "Reported intervals")+
      " · window "+bounds.start+"–"+bounds.end+" · page "+page+"/"+pages+" · linear only");
    const groups = RecordMapLayout.intervalGroups(rows,n,radius);
    for (const members of groups) {
      const current = members.findIndex(item=>item.row===selected);
      const active = current>=0;
      const anchor = members[active ? current : Math.floor(members.length/2)];
      const next = members[(current+1)%members.length];
      const label = members.length===1 ? anchor.row.enzyme :
        active ? anchor.row.enzyme+" +"+(members.length-1) : members.length+" rows";
      const description = members.map(({row})=>row.enzyme+" · "+row.start+"–"+row.end).join(", ")+
        (members.length>1 ? ". Activate to inspect "+next.row.enzyme+"." : "");
      const info = {description,active,index:members[0].index,activate:()=>inspect(next.row)};
      const group = reportTarget(svg,info);
      const mid = ang(anchor.edge);
      const [x,y] = point(mid,radius);
      add(group,"circle",{cx:x,cy:y,r:9,fill:"transparent"});
      const d = active ? 7 : 6;
      add(group,"path",{class:"report-symbol",d:"M"+[x,y-d]+"L"+[x+d,y]+"L"+[x,y+d]+"L"+[x-d,y]+"Z",
        fill:active ? "#7a153a" : ink,stroke:"white","stroke-width":1.5});
      if (members.length>1) add(group,"circle",{cx:x,cy:y,r:2,fill:"white"});
      sides[Number(x>=0)].push({info,label,x,baseY:y,edgeX:x,y,
        priority:active ? -2 : -1,size:members.length});
    }
    return groups.length<rows.length;
  }

  function circular(svg, view) {
    const {n, rotation, features, chosen, parts, first, last} = view;
    const w = Math.max(430, svg.clientWidth);
    const compact = w < 590;
    const pitch = compact ? 17 : 22;
    const maxTracks = compact ? 4 : 6;
    const pack = view.historical ? RecordMapLayout.savedLayout : layout;
    const packed = pack(features,chosen?.key,n,maxTracks,n/640);
    const depth = Math.max(1,packed.count) * pitch + 12 + (view.overlay ? 21 : 0);
    const r = Math.max(90,Math.min(w * .21, w * .5 - depth - (compact ? 45 : 116),
      (view.expanded ? 320 : 248) - depth));
    const outer = r + depth;
    const h = Math.round(2 * outer + 52);
    svg.setAttribute("viewBox",[-w/2,-h/2,w,h+(view.historical ? 34 : view.overlay ? 20 : 0)].join(" "));
    const ang = edge => angle(edge,n,rotation);
    const line = (parent, radius, a, b, attrs) => add(parent,"path",{
      d:"M"+point(a,radius)+arc(radius,a,b),fill:"none",...attrs});
    const text = (x,y,cls,str) => add(svg,"text",{x,y,class:cls,"text-anchor":"middle"},str);
    add(svg,"circle",{r:r-2,fill:"#f7fafc"});
    add(svg,"circle",{r,stroke:"#233f56","stroke-width":3,fill:"none"});
    add(svg,"circle",{r:r-5,stroke:"#9aacbb","stroke-width":1,fill:"none"});
    const tickRadius = r - Math.max(32,n.toLocaleString().length*3+21);
    for (const tick of ticks(n,tickRadius)) {
      const t = ang(tick.edge);
      const [x1,y1] = point(t,r-6);
      const [x2,y2] = point(t,r-(tick.label ? 16 : 10));
      add(svg,"line",{x1,y1,x2,y2,stroke:tick.label ? "#4f687c" : "#94a9bb"});
      if (tick.label) text(...point(t,tickRadius),"map-tick",tick.label);
    }
    const selection = add(svg,"g",{class:"selection-arcs"});
    function highlight(intervals) {
      selection.replaceChildren();
      for (const [a,b] of intervals) {
        line(selection,r,ang(a-1),ang(b),{stroke:"#13b69b","stroke-width":9});
        for (const edge of [a-1,b]) {
          const [cx,cy] = point(ang(edge),r);
          add(selection,"circle",{cx,cy,r:4,fill:"white",stroke:"#097a6c","stroke-width":2});
        }
      }
    }
    if (view.historical) {
      // Draw a single continuous selection, with handles only at the two saved ends.
      if (chosen) highlight([[chosen.start, chosen.end + (chosen.start>chosen.end ? n : 0)]]);
    } else highlight(parts(view.current));
    if (first!==1 || last!==n) {
      line(svg,r-6,ang(first-1),ang(last),{stroke:"#275abd","stroke-width":4,"stroke-dasharray":"4 2"});
    }
    add(svg,"path",{d:"M0 "+(-r+10)+"v-18M3 "+(-r-6)+"l8 6 -8 6",stroke:"#162f47",
      "stroke-width":2,fill:"none",transform:"rotate("+rotation+")",class:"origin-flag"});
    const name = text(0,-8,"map-name",fit(view.name,(r-48)*1.23));
    add(name,"title",{},view.name);
    text(0,14,"map-length",n.toLocaleString()+" bp");
    text(0,34,"map-topology","CIRCULAR");
    if (view.historical) {
      text(0,h/2+2,"product-caption",view.historical+" · "+packed.items.length+" shown");
      text(0,h/2+20,"product-caption","Current scale · original revision and topology unverified");
    }

    const sides = [[],[]];
    let inside = 0;
    for (const {f, lane, spans, priority} of packed.items) {
      const radius = r + pitch * (lane + 1);
      const group = target(svg,f,view);
      const half = compact ? 6 : 8;
      for (const [start,end,strand] of spans) {
        const a = ang(start), b = ang(end);
        const fill = view.historical && chosen===f ? "#08766d" : color(f);
        add(group,"path",{d:arrow(radius,a,b,strand,half),fill,class:"map-arrow"});
        if (view.historical && (b-a)*radius<4) {
          const [cx,cy] = point((a+b)/2,radius);
          add(group,"circle",{cx,cy,r:3,fill});
        }
        if ((b-a)*radius < 10) line(group,radius,a,b,{stroke:"transparent","stroke-width":12,"stroke-linecap":"round"});
      }
      const [start,end] = spans.reduce((prev,cur) => cur[1]-cur[0] > prev[1]-prev[0] ? cur : prev);
      const mid = ang((start+end)/2);
      const size = (ang(end)-ang(start))*radius;
      // Use an upright text path on wide, known-contrast segments.
      if (!compact && !f.color && f.label.length < 45 && size > measure.measureText(f.label).width+36) {
        const reverse = Math.cos(mid) < 0;
        const id = "map-track-"+inside++;
        const a = ang(reverse ? end : start), b = ang(reverse ? start : end);
        line(group,radius,a,b,{id});
        const label = add(group,"text",{dy:4,class:"inside-label","text-anchor":"middle"});
        const path = add(label,"textPath",{href:"#"+id,startOffset:"50%"},f.label);
        path.setAttributeNS("http://www.w3.org/1999/xlink","xlink:href","#"+id);
      } else {
        const [x,y] = point(mid,radius+half+2);
        const [edgeX,edgeY] = point(mid,outer);
        sides[Number(x>=0)].push({f,x,baseY:y,edgeX,y:edgeY,priority,size});
      }
    }
    const grouped = view.overlay && reportTrack(svg,view,outer-6,sides,line,text,h/2+8);
    let hidden = 0;
    sides.forEach((items,i) => {
      const sign = i ? 1 : -1;
      const column = outer + 16;
      const available = w/2-column-12;
      const placed = available < 29 ? [] : labels(items, -outer, outer, compact ? 22 : 24);
      hidden += items.length - placed.length;
      for (const {f,info,label,x,baseY,edgeX,y,labelY} of placed) {
        const group = info ? reportTarget(svg,info,false) : target(svg,f,view,false);
        const leader = info ? "M"+[x+sign*7,y] : "M"+[x,baseY]+"L"+[edgeX,y];
        add(group,"path",{d:leader+"L"+[sign*(column-8),labelY],
          fill:"none",stroke:info ? "#cc8099" : "#9cabbc","stroke-width":1.1,"pointer-events":"none"});
        if (!info) add(group,"circle",{cx:x,cy:baseY,r:2.6,fill:color(f)});
        add(group,"text",{x:sign*column,y:labelY+4,"text-anchor":i?"start":"end",
          class:"outside-label"},fit(info ? label : f.label,available));
      }
    });
    return {omitted:packed.omitted,hidden,grouped,highlight,
      at:p=>position(p.x,p.y,n,rotation),canStart:p=>Math.hypot(p.x,p.y)>r-42};
  }

  function linear(svg,view) {
    const {first,last,features,parts,current} = view;
    const span = last-first+1;
    const x = pos => 50 + (pos-first)*660/span;
    const lanes = Array(6).fill(-Infinity);
    const base = 54;
    add(svg,"path",{d:"M50 54H710",stroke:"#68849a","stroke-width":3});
    const count = Math.min(5,span-1);
    for (let i=0;i<=count;i++) {
      const pos = first+Math.round((span-1)*i/(count||1));
      add(svg,"text",{x:x(pos),y:29,"text-anchor":"middle",class:"map-tick"},pos.toLocaleString());
    }
    const selection = add(svg,"g",{class:"selection-arcs"});
    function highlight(intervals) {
      selection.replaceChildren();
      for (const [a,b] of intervals) {
        if (a<=last && b>=first) add(selection,"path",{d:"M"+x(Math.max(a,first))+" 54H"+x(Math.min(last,b)+1),
          stroke:"#13b69b","stroke-width":10});
      }
    }
    highlight(parts(current));
    let omitted = 0, depth = 0, drawn = 0;
    for (const f of features) {
      let group;
      for (const [a,b,strand] of parts(f)) {
        if (b < first || a > last) continue;
        const left = Math.max(a,first), right = Math.min(b,last);
        const lane = lanes.findIndex(stop=>stop<left);
        if (lane<0 || drawn>=400) { omitted++; continue; }
        drawn++;
        lanes[lane]=right+span/160;
        depth=Math.max(depth,lane+1);
        const y=base+(lane+1)*24;
        const from=x(left), to=x(right+1), head=Math.min((to-from)*.48,9);
        const forward = strand===1 && b<=last ? head : 0;
        const reverse = strand===-1 && a>=first ? head : 0;
        group ||= target(svg,f,view);
        add(group,"path",{d:"M"+[from,y]+"L"+[from+reverse,y-7]+"H"+(to-forward)+
          "L"+[to,y]+"L"+[to-forward,y+7]+"H"+(from+reverse)+"Z",fill:color(f),class:"map-arrow"});
        if (!f.color && to-from > measure.measureText(f.label).width+22)
          add(group,"text",{x:(from+to)/2,y:y+4,"text-anchor":"middle",class:"inside-label"},f.label);
      }
    }
    svg.setAttribute("viewBox","0 0 760 "+(base+depth*24+24));
    return {omitted,highlight,at:p=>clamp(first+Math.floor((p.x-50)*span/660),first,last),canStart:()=>true};
  }

  function draw(svg, view, round) {
    const attr = view.historical ? "data-product" : "data-feature";
    const previous = svg.contains(document.activeElement) && document.activeElement.getAttribute(attr);
    const previousReport = svg.contains(document.activeElement) && document.activeElement.dataset.report;
    svg.replaceChildren();
    const plot = round ? circular(svg,view) : linear(svg,view);
    if (previous) svg.querySelector('['+attr+'="'+previous+'"]')?.focus({preventScroll:true});
    if (previousReport) svg.querySelector('[data-report="'+previousReport+'"]')?.focus({preventScroll:true});
    if (view.historical) {
      svg.onpointerdown = svg.onpointermove = svg.onpointercancel = svg.onpointerup = null;
      return plot;
    }
    const pointer = event => new DOMPoint(event.clientX,event.clientY).matrixTransform(svg.getScreenCTM().inverse());
    let anchor;
    svg.onpointerdown = e => {
      if (!e.isPrimary || e.button!==0 || e.target.closest(".map-target") || !plot.canStart(pointer(e))) return;
      anchor = plot.at(pointer(e));
      svg.setPointerCapture(e.pointerId);
    };
    const interval = e => {
      const pos = plot.at(pointer(e));
      return round || anchor<=pos ? [anchor,pos] : [pos,anchor];
    };
    svg.onpointermove = e => {
      if (anchor==null || !e.isPrimary) return;
      const [start,end] = interval(e);
      plot.highlight(view.parts({start,end}));
      view.preview(start,end);
    };
    svg.onpointercancel = () => {
      anchor=null;
      plot.highlight(view.parts(view.current));
      view.preview();
    };
    svg.onpointerup = e => {
      if (anchor==null || !e.isPrimary) return;
      const [start,end] = interval(e);
      anchor = null;
      view.select(start,end);
    };
    return plot;
  }
  return {draw,color};
})();
