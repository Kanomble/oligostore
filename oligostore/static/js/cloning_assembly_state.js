(function (root, factory) {
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.RestrictionLigationSelection = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  function normalizeText(value) {
    return String(value || "").trim();
  }

  function normalizeList(values) {
    const output = [];
    (Array.isArray(values) ? values : []).forEach((value) => {
      const normalized = normalizeText(value);
      if (normalized && !output.includes(normalized)) {
        output.push(normalized);
      }
    });
    return output;
  }

  function normalizeFieldName(fieldName) {
    const normalized = normalizeText(fieldName);
    if (normalized === "vector_fragment_index") {
      return "vectorFragmentIndex";
    }
    if (normalized === "insert_fragment_index") {
      return "insertFragmentIndex";
    }
    if (normalized === "left_enzyme") {
      return "leftEnzyme";
    }
    if (normalized === "right_enzyme") {
      return "rightEnzyme";
    }
    if (normalized === "is_circular") {
      return "isCircular";
    }
    return normalized;
  }

  function createState(initial) {
    const source = initial || {};
    const leftEnzyme = normalizeText(source.leftEnzyme || source.left_enzyme);
    const rightEnzyme = normalizeText(source.rightEnzyme || source.right_enzyme);
    const selectedEnzymes = normalizeList(source.selectedEnzymes || source.selected_enzymes);
    return {
      vectorAsset: normalizeText(source.vectorAsset || source.vector_asset),
      insertAsset: normalizeText(source.insertAsset || source.insert_asset),
      assemblyStrategy: normalizeText(source.assemblyStrategy || source.assembly_strategy),
      isCircular: normalizeText(source.isCircular || source.is_circular),
      leftEnzyme,
      rightEnzyme,
      selectedEnzymes,
      vectorFragmentIndex: normalizeText(source.vectorFragmentIndex || source.vector_fragment_index),
      insertFragmentIndex: normalizeText(source.insertFragmentIndex || source.insert_fragment_index),
    };
  }

  function setField(state, fieldName, value) {
    const field = normalizeFieldName(fieldName);
    const current = createState(state);
    const next = createState({ ...current, [field]: value });
    if (["vectorAsset", "insertAsset", "assemblyStrategy", "leftEnzyme", "rightEnzyme"]
      .some((key) => current[key] !== next[key])) {
      next.vectorFragmentIndex = "";
      next.insertFragmentIndex = "";
    }
    return next;
  }

  function setSelectedEnzymes(state, values) {
    return createState({ ...state, selectedEnzymes: normalizeList(values) });
  }

  function selectionKey(state) {
    const { selectedEnzymes, ...reviewed } = createState(state);
    return JSON.stringify(reviewed);
  }

  return {
    createState,
    selectionKey,
    setField,
    setSelectedEnzymes,
  };
});
