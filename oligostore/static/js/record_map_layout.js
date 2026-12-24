/* Geometry uses zero-based edges. The rest of the viewer uses inclusive positions. */
const RecordMapLayout = (() => {
  "use strict";
  const tau = 2 * Math.PI;
  const mod = (x, n) => ((x % n) + n) % n;
  const clamp = (x, a, b) => Math.min(b, Math.max(a, x));
  const parts = (f, n) => f.parts || (f.start <= f.end ? [[f.start, f.end, f.strand]] :
    [[f.start, n, f.strand], [1, f.end, f.strand]]);
  const point = (angle, r) => [r * Math.sin(angle), -r * Math.cos(angle)];
  const angle = (edge, n, rotation) => tau * (edge / n + rotation / 360);
  const position = (x, y, n, rotation) =>
    clamp(1 + Math.floor(mod(Math.atan2(x, -y) / tau - rotation / 360, 1) * n + 1e-9), 1, n);

  function ticks(n, radius) {
    const target = n / Math.max(4, Math.floor(tau * radius / 58));
    const scale = 10 ** Math.floor(Math.log10(target));
    const step = Math.max(1, [1, 2, 5, 10].find(k => k * scale >= target) * scale);
    const minor = step % 5 === 0 ? step / 5 : step;
    const marks = [{edge: 0, label: "1"}];
    for (let pos = minor; pos <= n; pos += minor) {
      if (pos <= 1 || n - pos < minor / 2) continue;
      const label = pos % step === 0 && Math.min(pos - 1, n - pos + 1) >= step * 0.78;
      marks.push({edge: pos - 1, label: label ? pos.toLocaleString() : ""});
    }
    return marks;
  }

  function segments(feature, n) {
    const spans = parts(feature, n).map(([a,b,s]) => [a - 1,b,s]).sort((a,b) => a[0] - b[0]);
    const first = spans[0], last = spans[spans.length-1];
    // Join the two contiguous halves before drawing the arrowhead.
    if (spans.length > 1 && first[0] === 0 && last[1] === n && first[2] === last[2]) {
      last[1] += first[1];
      spans.shift();
    }
    return spans;
  }

  function layout(features, selected, n, limit, gap) {
    const rank = f => f.key === selected ? 0 : f.binding || ["CDS","gene"].includes(f.type) ? 1 :
      f.type === "source" ? 3 : 2;
    const sorted = [...features].sort((a,b) => rank(a) - rank(b) || a.start - b.start);
    const lanes = [], items = [];
    let omitted = 0, budget = 400;
    for (const f of sorted) {
      const blocks = parts(f,n);
      if (blocks.length > budget) { omitted++; continue; }
      const free = lane => blocks.every(([a,b]) => lane.every(([c,d]) =>
        (b + gap < c || d + gap < a) && d + gap < a + n && b + gap < c + n));
      let lane = lanes.findIndex(free);
      if (lane === -1) {
        if (lanes.length >= limit) { omitted++; continue; }
        lane = lanes.push([]) - 1;
      }
      lanes[lane].push(...blocks);
      budget -= blocks.length;
      items.push({f, lane, spans: segments(f,n), priority: rank(f)});
    }
    return {items, omitted, count: lanes.length};
  }

  // Keep saved intervals in their original lanes unless a hidden one is selected.
  function savedLayout(features, selected, n, limit, gap) {
    const packed = layout(features,null,n,limit,gap);
    if (!selected) return packed;
    const visible = packed.items.find(item=>item.f.key===selected);
    if (!visible) return layout(features,selected,n,limit,gap);
    visible.priority = 0;
    return packed;
  }

  // Reserve slots for higher-priority labels first. Preserve angular order
  // on each side so connectors stay in the same order as their anchors.
  function labels(candidates, top, bottom, spacing) {
    const capacity = Math.floor((bottom - top) / spacing) + 1;
    const ordered = [...candidates].sort((a,b) => a.priority - b.priority || b.size - a.size)
      .slice(0, capacity).sort((a,b) => a.y - b.y);
    let next = top;
    return ordered.map((item, i) => {
      const y = clamp(item.y, next, bottom - spacing * (ordered.length - i - 1));
      next = y + spacing;
      return {...item, labelY: y};
    });
  }

  // Pack nearby hit targets in screen space, including across angle zero.
  // Each underlying row keeps its own exact displayed interval.
  function intervalGroups(rows,n,radius,spacing=18) {
    const points = rows.map((row,index)=>({row,index,edge:(row.start-1+row.end)/2}))
      .sort((a,b)=>a.edge-b.edge);
    const groups = [];
    const gap = spacing*n/(tau*radius);
    for (const item of points) {
      const current = groups[groups.length-1];
      if (!current || item.edge-current[current.length-1].edge>=gap) groups.push([item]);
      else current.push(item);
    }
    if (groups.length>1 && points[0].edge+n-points[points.length-1].edge<gap) {
      groups[0].unshift(...groups.pop());
    }
    return groups;
  }

  function arc(r, a, b) {
    if (Math.abs(b - a) >= tau - 1e-8) {
      const mid = (a + b) / 2;
      return arc(r, a, mid) + arc(r, mid, b);
    }
    return "A" + r + " " + r + " 0 " + (Math.abs(b-a) > Math.PI ? 1 : 0) +
      " " + (b > a ? 1 : 0) + " " + point(b, r);
  }

  function arrow(r, a, b, strand, half) {
    if (strand === -1) [a,b] = [b,a];
    const head = strand ? Math.sign(b-a) * Math.min(12/r, Math.abs(b-a) * 0.48) : 0;
    const neck = b - head;
    const tip = head ? "L" + point(neck,r+half+2) + "L" + point(b,r) +
      "L" + point(neck,r-half-2) : "";
    return "M" + point(a,r+half) + arc(r+half,a,neck) + tip +
      "L" + point(neck,r-half) + arc(r-half,neck,a) + "Z";
  }
  return {mod, clamp, parts, point, angle, position, ticks, segments, layout, savedLayout, labels, intervalGroups, arc, arrow};
})();
if (typeof module !== "undefined") module.exports = RecordMapLayout;
