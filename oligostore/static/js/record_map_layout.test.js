const test = require("node:test");
const assert = require("node:assert/strict");
const map = require("./record_map_layout.js");

test("reported intervals use inclusive edges and keep duplicate rows distinct", () => {
  const rows = [{start:42,end:45},{start:300,end:300},{start:42,end:45}];
  const groups = map.intervalGroups(rows,1000,165);
  assert.deepEqual(groups.map(group=>group.map(item=>item.index)),[[0,2],[1]]);
  assert.equal(groups[0][0].edge,43);
  assert.equal(groups[1][0].edge,299.5);
  assert.strictEqual(groups[0][1].row,rows[2]);
  assert.equal(rows[1].start,300);
});

test("report markers group in screen space, including across angle zero", () => {
  const rows = [{start:1,end:1},{start:500,end:501},{start:1000,end:1000}];
  assert.deepEqual(map.intervalGroups(rows,1000,160).map(group=>group.map(i=>i.index)),[[2,0],[1]]);
  const close = [{start:1,end:2},{start:24,end:25}];
  assert.equal(map.intervalGroups(close,1000,90).length,1);
  assert.equal(map.intervalGroups(close,1000,200).length,2);
  assert.deepEqual(map.intervalGroups([],1000,90),[]);
});

test("rotated polar coordinates round-trip at both edges and around the origin", () => {
  for (const n of [1,2,7,6400,16000000]) {
    for (const degrees of [0,15,90,180,270,345]) {
      for (const pos of [1,Math.ceil(n/2),n]) {
        const [x,y] = map.point(map.angle(pos-.5,n,degrees),140);
        assert.equal(map.position(x,y,n,degrees),pos);
      }
    }
  }
  assert.equal(map.position(0,-100,6400,0),1);
  assert.equal(map.position(100,0,6400,90),1);
});

test("ticks are bounded, unique and adaptive on very short and long records", () => {
  for (const n of [1,2,4,19,99,6400,80000000]) {
    const ticks=map.ticks(n,125);
    assert.deepEqual(ticks[0],{edge:0,label:"1"});
    assert.equal(new Set(ticks.map(t=>t.edge)).size,ticks.length);
    assert.ok(ticks.length<=75);
    assert.ok(ticks.every(t=>Number.isInteger(t.edge) && t.edge>=0 && t.edge<n));
  }
});

test("a boundary-spanning annotation is a single continuous arrow on either strand", () => {
  for (const strand of [1,-1]) {
    assert.deepEqual(map.segments({start:95,end:10,strand},100),[[94,110,strand]]);
    assert.deepEqual(map.segments({parts:[[1,10,strand],[95,100,strand]]},100),[[94,110,strand]]);
  }
  assert.equal(map.segments({parts:[[1,10,-1],[95,100,1]]},100).length,2);
});

test("disjoint parts share one track and allow intervening space to be reused", () => {
  const features = [{key:"a",start:2,parts:[[2,10,1],[72,92,1]]},
    {key:"b",start:20,end:51},{key:"c",start:73,end:74},{key:"d",start:3,end:6}];
  const {items,count} = map.layout(features,null,100,5,0);
  assert.equal(count,2);
  assert.deepEqual(Object.fromEntries(items.map(item=>[item.f.key,item.lane])),{a:0,b:0,c:1,d:1});
  assert.equal(items[0].spans.length,2);
});

test("track conflicts across the seam and dense selections obey the budget", () => {
  const seam = [{key:"a",start:1,end:3},{key:"b",start:99,end:100}];
  assert.equal(map.layout(seam,null,100,4,2).count,2);
  const items = Array.from({length:200},(_,i)=>({key:String(i),start:2,end:22}));
  const packed=map.layout(items,"192",100,6,1);
  assert.equal(packed.items[0].f.key,"192");
  assert.equal(packed.omitted,194);
  assert.equal(packed.items.length,6);
});

test("saved intervals stay in place and hidden rows can claim a track", () => {
  const rows = [{key:"a",start:1,end:30},{key:"b",start:90,end:5},{key:"c",start:98,end:8}];
  const initial = map.savedLayout(rows,null,100,2,0);
  const selected = map.savedLayout(rows,"b",100,2,0);
  assert.deepEqual(initial.items.map(item=>item.lane),selected.items.map(item=>item.lane));
  assert.equal(selected.items[1].f.key,"b");
  assert.equal(selected.items[1].priority,0);
  assert.deepEqual(selected.items[1].spans,[[89,105,undefined]]);
  const revealed = map.savedLayout(rows,"c",100,2,0);
  assert.equal(revealed.items[0].f.key,"c");
  assert.equal(revealed.omitted,1);
});

test("external labels keep order and spacing, reserving room for selection", () => {
  const input = Array.from({length:120},(_,i)=>({y:97+i/80,priority:i===119?0:2,size:i+1}));
  const placed=map.labels(input,-100,100,20);
  assert.equal(placed.length,11);
  assert.ok(placed.some(item=>item.priority===0));
  for (const [i,item] of placed.entries()) {
    assert.ok(item.labelY>=-100 && item.labelY<=100);
    if (i) {
      assert.ok(item.labelY-placed[i-1].labelY>=20);
      assert.ok(item.y>=placed[i-1].y);
    }
  }
});

test("full circles, short arrows and opposite strands produce finite paths", () => {
  for (const end of [1e-10,1,2*Math.PI]) {
    const path = map.arrow(128,0,end,1,7);
    assert.doesNotMatch(path,/NaN|Infinity/);
    assert.notEqual(path,map.arrow(128,0,end,-1,7));
    assert.ok(path.endsWith("Z"));
  }
  assert.equal(map.arc(80,0,2*Math.PI).split("A").length,3);
});
