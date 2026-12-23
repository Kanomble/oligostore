const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");
const vm = require("node:vm");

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

test("the form invalidates stale results before the next paint and preserves overlay-only edits", () => {
  const handlers = {};
  const elements = {};
  for (const [name, value] of Object.entries({
    left_enzyme: "A", right_enzyme: "A", is_circular: "0",
    vector_fragment_index: "issued-one", insert_fragment_index: "issued-two",
    selected_enzymes: "",
  })) {
    elements[name] = { name, value, closest: () => null };
  }
  elements.selected_enzymes.options = [{ value: "B", selected: false }];
  const preview = {};
  const stale = {};
  const button = { classList: { toggle() {} } };
  const save = { dataset: {}, querySelector: () => button };
  const document = {
    getElementById: (id) => id === "cloning-assembly-preview-form" ? { elements } : null,
    querySelector: (selector) => ({
      "[data-cloning-save-form]": save,
      "[data-preview-stale]": stale,
    })[selector],
    querySelectorAll: (selector) => selector === "[data-cloning-authoritative-preview]" ? [preview] : [],
    addEventListener(name, fn) { (handlers[name] ??= []).push(fn); },
  };
  const window = { RestrictionLigationSelection: selection, requestAnimationFrame: () => 1 };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "cloning_assembly_preview.js"), "utf8"), { document, window });
  const change = (target) => handlers.change.forEach((handler) => handler({ target }));
  elements.selected_enzymes.options[0].selected = true;
  change(elements.selected_enzymes);
  assert.equal(button.disabled, false);
  assert.equal(elements.vector_fragment_index.value, "issued-one");
  elements.is_circular.value = "1";
  change(elements.is_circular);
  assert.equal(button.disabled, true);
  assert.equal(preview.hidden, true);
  assert.equal(stale.hidden, false);
  elements.is_circular.value = "0";
  change(elements.is_circular);
  assert.equal(button.disabled, false);
  elements.left_enzyme.value = "B";
  change(elements.left_enzyme);
  assert.equal(elements.insert_fragment_index.disabled, true);
  assert.equal(elements.vector_fragment_index.value, "");
  assert.equal(button.disabled, true);
});
