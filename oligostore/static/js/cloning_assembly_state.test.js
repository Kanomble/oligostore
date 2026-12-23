const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const selection = require("./cloning_assembly_state");

test("createState stores restriction-ligation form selections", () => {
  const state = selection.createState({
    vector_asset: "sequence_file:1:vec1",
    insert_asset: "sequence_file:2:ins1",
    assembly_strategy: "restriction_ligation",
    is_circular: "1",
    left_enzyme: " EcoRI ",
    right_enzyme: "BamHI",
    selectedEnzymes: ["EcoRI", "EcoRI", "", "BamHI"],
    vector_fragment_index: "2",
    insert_fragment_index: "1",
  });

  assert.equal(state.vectorAsset, "sequence_file:1:vec1");
  assert.equal(state.insertAsset, "sequence_file:2:ins1");
  assert.equal(state.assemblyStrategy, "restriction_ligation");
  assert.equal(state.isCircular, "1");
  assert.equal(state.leftEnzyme, "EcoRI");
  assert.equal(state.rightEnzyme, "BamHI");
  assert.deepEqual(state.selectedEnzymes, ["EcoRI", "BamHI"]);
  assert.equal(state.vectorFragmentIndex, "2");
  assert.equal(state.insertFragmentIndex, "1");
});

test("overlays never derive a plan, including when cleared", () => {
  const state = selection.setSelectedEnzymes({}, ["A", "B"]);
  assert.equal(state.leftEnzyme, "");
  assert.equal(state.rightEnzyme, "");
  assert.deepEqual(selection.setSelectedEnzymes(state, []).selectedEnzymes, []);
});

test("overlay edits leave preview and signed choices current", () => {
  const state = selection.createState({ leftEnzyme: "A", rightEnzyme: "B", vectorFragmentIndex: "issued" });
  const changed = selection.setSelectedEnzymes(state, ["C", "D"]);
  assert.equal(selection.selectionKey(changed), selection.selectionKey(state));
  assert.equal(changed.vectorFragmentIndex, "issued");
  assert.deepEqual(selection.setSelectedEnzymes(changed, []).selectedEnzymes, []);
});

test("changing plan inputs clears both signed choices", () => {
  const initial = selection.createState({ vectorFragmentIndex: "one", insertFragmentIndex: "two" });
  for (const field of ["left_enzyme", "right_enzyme", "vectorAsset", "insertAsset", "assemblyStrategy"]) {
    const next = selection.setField(initial, field, "changed");
    assert.equal(next.vectorFragmentIndex, "");
    assert.equal(next.insertFragmentIndex, "");
    assert.notEqual(selection.selectionKey(initial), selection.selectionKey(next));
  }
});

test("topology and fragment edits invalidate the reviewed preview", () => {
  const state = selection.createState({ isCircular: "0" });
  for (const field of ["is_circular", "vector_fragment_index", "insert_fragment_index"]) {
    assert.notEqual(selection.selectionKey(state), selection.selectionKey(selection.setField(state, field, "1")));
  }
});
test("preview interaction script does not programmatically submit on selection changes", () => {
  const source = fs.readFileSync(
    path.join(__dirname, "cloning_assembly_preview.js"),
    "utf8"
  );

  assert.doesNotMatch(source, /requestSubmit/);
  assert.doesNotMatch(source, /HTMLFormElement\.prototype\.submit/);
  assert.doesNotMatch(source, /submitPreviewWhenReady/);
});

test("preview interaction script paginates the enzyme selection table", () => {
  const source = fs.readFileSync(
    path.join(__dirname, "cloning_assembly_preview.js"),
    "utf8"
  );

  assert.match(source, /ENZYME_TABLE_PAGE_SIZE/);
  assert.match(source, /data-cloning-enzyme-prev-page/);
  assert.match(source, /data-cloning-enzyme-next-page/);
  assert.match(source, /data-cloning-enzyme-page-info/);
});
