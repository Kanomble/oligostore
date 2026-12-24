const test = require("node:test");
const assert = require("node:assert/strict");
const {rowsForPage} = require("./record_window_report.js");

const rows = [
  {enzyme:"Example 12",start:14,end:16},
  {enzyme:"Other",start:2,end:6},
  {enzyme:"Example 3",start:14,end:15},
  {enzyme:"Example 3",start:27,end:29},
];
test("window review filters names and retains duplicate report rows", () => {
  const view = rowsForPage(rows,"  EXAMPLE  ","name",0);
  assert.deepEqual(view.rows,[rows[2],rows[3],rows[0]]);
  assert.equal(view.total,3);
  assert.equal(rowsForPage(rows,"unknown","name",0).total,0);
  assert.equal(rowsForPage([],"","name",0).total,0);
});
test("report ordering leaves the original response untouched", () => {
  assert.deepEqual(rowsForPage(rows,"","position",0).rows,[rows[1],rows[2],rows[0],rows[3]]);
  assert.deepEqual(rowsForPage(rows,"","reverse",0).rows,[rows[1],rows[0],rows[2],rows[3]]);
  assert.deepEqual(rowsForPage(rows,"","original",0).rows,rows);
  assert.equal(rows[0].enzyme,"Example 12");
});
test("page limits hold across narrowed filters and invalid URL state", () => {
  const large = Array.from({length:53},(_,index)=>({enzyme:"Index "+index,start:1,end:3}));
  const last = rowsForPage(large,"","original",100);
  assert.equal(last.page,2);
  assert.deepEqual(last.rows,large.slice(50));
  assert.equal(rowsForPage(large,"Index 50","original",2).page,0);
  for (const invalid of [-1,NaN,Infinity,1.25])
    assert.equal(rowsForPage(large,"","original",invalid).page,0);
});
